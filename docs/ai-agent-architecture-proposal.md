# AI Agent Architecture & Knowledge Proposal — QueryGuard (`langgraph-sql-operator`)

**Tài liệu:** Architecture Proposal & Technical Knowledge Reference  
**Dự án:** QueryGuard — Autonomous Text-to-SQL & Database Action Agent  
**Phạm vi:** Giải thích toàn bộ nền tảng lý thuyết, design patterns, cơ chế vận hành, bảo mật và đề xuất kiến trúc AI Agent cho giai đoạn triển khai Backend (`backend/app/agent/` & `backend/app/api/`).  
**Stack thực tế đã cài trong dự án:** `langgraph==1.2.24`, `langchain-core==1.8.4`, `langchain-google-genai==4.5.2`, `langgraph-checkpoint-sqlite==3.1.3`, `langsmith==0.16.1`, `fastapi==0.165.0`, `sse-starlette==3.7.1`, SQLite (`data/business.db`).

---

## Mục lục

1. [Tư duy cốt lõi: Vì sao cần AI Agent thay vì Single-Prompt LLM?](#1-tư-duy-cốt-lõi-vì-sao-cần-ai-agent-thay-vì-single-prompt-llm)
2. [Nền tảng LangGraph: StateGraph, State, Reducers, Nodes & Edges](#2-nền-tảng-langgraph-stategraph-state-reducers-nodes--edges)
3. [Pattern 1: Intent Routing & Structured Output (FR-01, FR-02)](#3-pattern-1-intent-routing--structured-output-fr-01-fr-02)
4. [Pattern 2: Tool Calling & Phân tách quyền tối thiểu (FR-03..FR-06, NFR-02)](#4-pattern-2-tool-calling--phân-tách-quyền-tối-thiểu-fr-03fr-06-nfr-02)
5. [Pattern 3: ReAct Loop & Self-Correction / Reflection (FR-07, FR-08)](#5-pattern-3-react-loop--self-correction--reflection-fr-07-fr-08)
6. [Pattern 4: Human-in-the-Loop (HITL) Governance & State Editing (FR-09, FR-10)](#6-pattern-4-human-in-the-loop-hitl-governance--state-editing-fr-09-fr-10)
7. [Pattern 5: Memory, Checkpointing & Thread Persistence (FR-13)](#7-pattern-5-memory-checkpointing--thread-persistence-fr-13)
8. [Pattern 6: Real-Time Streaming Observability qua SSE (FR-11, NFR-01)](#8-pattern-6-real-time-streaming-observability-qua-sse-fr-11-nfr-01)
9. [Pattern 7: Tracing, Auditing & Testing cho AI Agent (NFR-03)](#9-pattern-7-tracing-auditing--testing-cho-ai-agent-nfr-03)
10. [Rủi ro thực tế, Edge Cases & Đề xuất cấu trúc triển khai Backend](#10-rủi-ro-thực-tế-edge-cases--đề-xuất-cấu-trúc-triển-khai-backend)

---

## 1. Tư duy cốt lõi: Vì sao cần AI Agent thay vì Single-Prompt LLM?

Trong hệ thống LLM thực tế, thường có 3 mức độ kiến trúc:

| Cấp độ | Cơ chế | Điểm mạnh | Hạn chế với bài toán Text-to-SQL |
| :--- | :--- | :--- | :--- |
| **1. Single-Prompt LLM** | 1 prompt → 1 câu SQL → chạy thẳng | Đơn giản, độ trễ thấp | Dễ bịa tên bảng/cột (*Schema Hallucination*); lỗi SQL là crash ngay; không có cơ chế kiểm duyệt thao tác ghi. |
| **2. Linear Chain (DAG)** | Luồng cố định `A -> B -> C` | Dễ dự đoán, kiểm soát tốt | Không có vòng lặp quay lại sửa lỗi; mọi câu hỏi (kể cả *"Xin chào"*) đều phải đi qua toàn bộ pipeline tốn token. |
| **3. Stateful AI Agent (LangGraph)** | Đồ thị có trạng thái, có vòng lặp, biết dùng công cụ và tạm dừng chờ con người | Tự khám phá schema, tự sửa lỗi khi SQL fail, dừng đúng chỗ trước khi ghi DB, lưu trạng thái theo phiên | Phức tạp hơn: cần kiểm soát giới hạn vòng lặp (*bounded autonomy*), guardrails nhiều lớp và observability. |

### Cách QueryGuard giải quyết 3 bài toán trong `PRD.md`

1. **Schema Hallucination** → Giải quyết bằng **Autonomous Schema Discovery** (`list_tables` → `get_table_schema` lấy DDL + 3 dòng mẫu trước khi viết SQL, đặc biệt để phát hiện cột viết tắt như `ord_st_cd`).
2. **Lack of Self-Recovery** → Giải quyết bằng **Reflection Loop**: bắt `sqlite3.Error`, trả traceback về cho LLM như một `ToolMessage` để tự phân tích và sửa lại câu SQL (giới hạn cứng `max_retries = 3`).
3. **Data Integrity & Security Risks** → Giải quyết bằng **Defense-in-Depth + HITL Governance**: tách riêng tool đọc (`mode=ro`) và tool ghi, đồng thời đóng băng đồ thị (`interrupt_before`) trước mọi lệnh `INSERT`/`UPDATE`/`DELETE` để người vận hành **Approve / Edit & Approve / Reject**.

---

## 2. Nền tảng LangGraph: StateGraph, State, Reducers, Nodes & Edges

**LangGraph** mô hình hóa AI Agent dưới dạng một **Stateful Cyclic Graph (Đồ thị trạng thái có chu trình)** lấy cảm hứng từ Pregel / Finite State Machine.

### 2.1. Bốn khái niệm nền tảng

1. **State (Trạng thái dùng chung):**
   - Là một cấu trúc dữ liệu (`TypedDict` hoặc Pydantic model) lưu toàn bộ ngữ cảnh của phiên chạy: lịch sử hội thoại, ý định đã phân loại, số lần thử lại SQL, câu SQL cuối cùng, kết quả truy vấn...
   - Mọi node đều nhận `state` làm đầu vào và chỉ trả về **phần state cần cập nhật** (*partial update dict*), không cần trả về toàn bộ object.
2. **Reducer (Hàm hợp nhất trạng thái):**
   - Mặc định, nếu một key trong `State` không có reducer, giá trị mới sẽ **ghi đè (overwrite)** giá trị cũ (phù hợp cho `intent`, `retry_count`, `active_sql`).
   - Với `messages`, ta dùng `Annotated[list[AnyMessage], add_messages]`. Reducer `add_messages` hoạt động thông minh theo `message.id`:
     - Nếu `id` chưa có → **append** message mới vào cuối danh sách.
     - Nếu `id` đã tồn tại → **replace (cập nhật tại chỗ)** message có cùng `id`. *(Cơ chế này cực kỳ quan trọng cho tính năng **Edit & Approve** ở phần HITL!)*
3. **Node (Nút xử lý):**
   - Là một hàm Python (sync hoặc `async def`) thực hiện một đơn vị công việc rõ ràng: gọi LLM phân loại, gọi LLM sinh tool call, chạy SQL read-only, chạy SQL write, hoặc tổng hợp phản hồi.
4. **Edge & Conditional Edge (Cạnh nối & Nhánh điều kiện):**
   - **Normal Edge:** Chuyển tiếp cố định (`A -> B`).
   - **Conditional Edge:** Gọi một hàm Python thuần (router function) đọc `state` để quyết định node kế tiếp (`A -> B` hay `A -> C` hay `END`).

### 2.2. Đề xuất Graph State cho QueryGuard

```python
from typing import Annotated, Any, Literal, TypedDict
from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages


class AgentState(TypedDict):
    # Lịch sử hội thoại đầy đủ (HumanMessage, AIMessage, ToolMessage)
    messages: Annotated[list[AnyMessage], add_messages]
    # Kết quả từ intent_router (FR-01)
    intent: Literal["chitchat_or_out_of_scope", "database_task"] | None
    # Bộ đếm retry cho execute_read_sql trên mỗi turn người dùng (FR-08, max = 3)
    retry_count: int
    # Metadata phục vụ streaming & right canvas (SQL Query + Data Grid)
    last_sql: str | None
    last_sql_kind: Literal["read", "write"] | None
    last_result: dict[str, Any] | None
    last_error: str | None
```

### 2.3. Kiến trúc StateGraph tổng thể của QueryGuard

```mermaid
flowchart TD
    START(["START (User Message)"]) --> ROUTER["intent_router (Structured Output)"]

    ROUTER -->|"chitchat_or_out_of_scope"| CHAT["chitchat_respond (No DB Tools)"]
    CHAT --> END_NODE(["END"])

    ROUTER -->|"database_task"| AGENT["sql_agent (Gemini + bind_tools)"]

    AGENT -->|"No tool calls (Final Answer)"| END_NODE
    AGENT -->|"Calls list_tables / get_table_schema / execute_read_sql"| READ_TOOLS["read_tools (Auto-execute, mode=ro)"]
    AGENT -->|"Calls execute_write_sql"| WRITE_TOOLS["write_tools (HITL interrupt_before)"]

    READ_TOOLS -->|"SQL OK or Metadata OK"| AGENT
    READ_TOOLS -->|"SQL Error and retry_count < 3"| AGENT
    READ_TOOLS -->|"SQL Error and retry_count >= 3"| FAIL_SAFE["retry_exhausted_respond"]
    FAIL_SAFE --> END_NODE

    WRITE_TOOLS -->|"Approved / Edited & Executed (or Rejected ToolMessage)"| AGENT
```

> **Điểm thiết kế mấu chốt:** Nhìn vào sơ đồ trên, `read_tools` và `write_tools` được tách thành **2 node độc lập**. Nhờ đó, LangGraph chỉ cần đặt `interrupt_before=["write_tools"]` — toàn bộ quá trình khám phá schema và truy vấn đọc diễn ra tự động, còn mọi thao tác làm thay đổi dữ liệu đều chắc chắn bị chặn lại trước khi chạy.

---

## 3. Pattern 1: Intent Routing & Structured Output (FR-01, FR-02)

### 3.1. Vấn đề nếu không có Intent Router
Nếu đưa thẳng mọi tin nhắn người dùng (ví dụ *"Hi, bạn làm được gì?"* hoặc *"Hôm nay thời tiết sao?"*) vào `sql_agent` đã bind sẵn 4 DB tools:
- LLM phải nạp toàn bộ system prompt SQL + schema 4 tool ở mỗi turn (tốn input tokens và tăng độ trễ).
- Đôi khi LLM "nhiệt tình quá mức" vẫn gọi `list_tables` chỉ để trả lời câu chào.

### 3.2. Structured Output hoạt động thế nào?
Thay vì nhắc LLM bằng chữ *"Hãy trả lời đúng 1 từ là database_task"* (dễ bị LLM thêm dấu chấm, giải thích dài dòng làm vỡ code `if/else`), ta dùng **`llm.with_structured_output(RouteDecision)`**:

```python
from typing import Literal
from pydantic import BaseModel, Field


class RouteDecision(BaseModel):
    intent: Literal["chitchat_or_out_of_scope", "database_task"] = Field(
        description=(
            "Use 'database_task' if the user asks to query, analyze, inspect, "
            "update, insert, or delete data in the e-commerce database. "
            "Use 'chitchat_or_out_of_scope' for greetings or unrelated topics."
        )
    )
    reason: str = Field(description="Brief 1-sentence rationale for observability.")
```

- Dưới tầng SDK (`langchain-google-genai`), Gemini nhận JSON Schema sinh từ Pydantic và ép output tuân thủ đúng schema đó (qua native structured output / constrained decoding).
- Kết quả trả về là một object `RouteDecision` hợp lệ về mặt kiểu dữ liệu, giúp conditional edge rẽ nhánh **100% deterministic**.
- **Lưu ý multi-turn:** Khi phân loại intent, nên truyền kèm vài tin nhắn gần nhất (context window ngắn) vì người dùng có thể hỏi câu nối tiếp ngắn gọn như *"Còn thành phố Hà Nội thì sao?"* — nếu chỉ nhìn mỗi câu đó mà không có lịch sử, router có thể phân loại nhầm thành `out_of_scope`!

---

## 4. Pattern 2: Tool Calling & Phân tách quyền tối thiểu (FR-03..FR-06, NFR-02)

### 4.1. Bản chất của Tool Calling (Function Calling)
Một hiểu lầm phổ biến là "LLM tự chạy SQL trên database". Thực tế **LLM chỉ sinh text/JSON có cấu trúc**, còn mã Python của chúng ta mới là bên thực thi:

1. **Binding:** Backend truyền mô tả JSON của 4 tools (`name`, `description`, `parameters schema`) vào model qua `llm.bind_tools([...])`.
2. **Decision:** Dựa trên câu hỏi và ngữ cảnh, LLM quyết định trả lời trực tiếp **hoặc** sinh ra `AIMessage` chứa `tool_calls`:
   ```json
   {
     "id": "call_abc123",
     "name": "get_table_schema",
     "args": { "table_names": ["orders"] }
   }
   ```
3. **Execution:** LangGraph chuyển sang node tool (`read_tools` hoặc `write_tools`), gọi hàm Python tương ứng với `args`, nhận kết quả.
4. **Observation:** Kết quả được bọc thành `ToolMessage(tool_call_id="call_abc123", name="get_table_schema", content="...")` và append vào `state["messages"]`.
5. **Synthesis:** Graph quay lại `sql_agent`. Lúc này LLM đọc thấy `ToolMessage` trong lịch sử và quyết định gọi tiếp tool khác hay trả câu trả lời cuối cùng.

### 4.2. Vì sao phải có 4 tool tách biệt thay vì 1 tool `run_sql`?

| Tool | Quyền | Vai trò & Lý do tách riêng |
| :--- | :--- | :--- |
| `list_tables` | Read metadata | Bước khám phá nhẹ nhất: chỉ trả tên bảng (`customers`, `products`, `orders`, `order_items`), tiết kiệm token. |
| `get_table_schema` | Read metadata | Trả DDL + **3 dòng mẫu** (tái sử dụng `inspect_table` trong [schema.py](file:///home/levion/Documents/projects/langgraph-sql-operator/backend/app/db/schema.py)). 3 dòng mẫu giúp LLM biết định dạng dữ liệu thực tế (ví dụ `city = 'Ho Chi Minh City'` thay vì `'HCMC'`, `ord_st_cd = 'DELIVERED'` viết hoa). |
| `execute_read_sql` | Read data (`mode=ro`) | Chỉ chạy truy vấn đọc, được phép **auto-execute** không cần hỏi người dùng và nằm trong vòng lặp self-correction. |
| `execute_write_sql` | Mutate data (`rw`) | Chỉ chạy `INSERT`/`UPDATE`/`DELETE`, **bắt buộc bị chặn bởi HITL `interrupt_before`**. |

### 4.3. Phòng thủ nhiều lớp (Defense-in-Depth) cho SQL Execution

Không bao giờ tin tưởng 100% vào System Prompt (vì LLM có thể bị *Prompt Injection* hoặc ảo giác). `execute_read_sql` áp dụng **3 lớp phòng thủ độc lập**:

1. **Lớp 1 — Prompt & Tool Separation:** Hướng dẫn rõ `execute_read_sql` chỉ dùng cho `SELECT`.
2. **Lớp 2 — Programmatic SQL Guardrail (Python):**
   - Chuẩn hóa câu SQL: loại bỏ SQL comments (`-- ...`, `/* ... */`) và khoảng trắng thừa.
   - Chặn **stacked queries** (nhiều câu lệnh ngăn cách bởi `;`, chỉ cho phép tối đa 1 dấu `;` ở cuối chuỗi sau khi strip).
   - Chỉ chấp nhận câu lệnh bắt đầu bằng `SELECT` hoặc `WITH` (CTE dẫn tới `SELECT`).
   - Kiểm tra token/keyword (tránh false-positive trên chuỗi literal nếu cần, hoặc chặn chặt toàn bộ từ khóa nguy hiểm: `INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`, `CREATE`, `REPLACE`, `ATTACH`, `DETACH`, `PRAGMA`, `VACUUM`, `REINDEX`).
   - Áp dụng giới hạn số dòng tối đa trả về (ví dụ `MAX_ROWS = 100`) để bảo vệ Context Window của LLM.
3. **Lớp 3 — Driver / OS-Level Read-Only (`NFR-02`):**
   - Mở SQLite bằng `connect_read_only()` (`file:<path>?mode=ro`, `uri=True`) đã triển khai trong [connection.py](file:///home/levion/Documents/projects/langgraph-sql-operator/backend/app/db/connection.py). Ngay cả khi lớp 2 bị qua mặt bằng một cú pháp SQLite ít gặp, bản thân SQLite engine vẫn trả `OperationalError: attempt to write a readonly database`.

Với `execute_write_sql`, vẫn cần guardrail chặn **DDL/system commands** (`DROP`, `ALTER`, `ATTACH`, `PRAGMA`, multi-statement `;`) — kể cả khi người dùng tự sửa SQL ở nút **Edit & Approve**!

---

## 5. Pattern 3: ReAct Loop & Self-Correction / Reflection (FR-07, FR-08)

### 5.1. Cơ chế ReAct + Error-as-Observation
**ReAct (Reasoning + Acting)** là mô hình cho phép Agent xen kẽ giữa suy luận và hành động. Khi kết hợp với **Reflection (tự phản chiếu từ lỗi)**, lỗi database không còn là exception làm sập HTTP request mà trở thành **tín hiệu học tức thời (observation)** cho vòng lặp kế tiếp.

### 5.2. Minh họa luồng chạy thực tế của `TC-02`
Prompt người dùng: *"Calculate total revenue grouped by order status."*

1. **Lần thử 1 (`retry_count = 0`):**
   - Agent đoán tên cột phổ biến là `status` và gọi `execute_read_sql("SELECT status, SUM(total_amt) FROM orders GROUP BY status")`.
   - SQLite ném lỗi: `sqlite3.OperationalError: no such column: status`.
   - Node `read_tools` **bắt exception**, tăng `retry_count = 1`, và trả về `ToolMessage`:
     ```text
     SQL_ERROR (attempt 1/3): no such column: status.
     Hint: Call get_table_schema to verify exact column names before retrying.
     ```
2. **Reflection (Phản chiếu):**
   - `sql_agent` đọc `ToolMessage` lỗi → nhận ra mình chưa kiểm tra schema của bảng `orders` → gọi `get_table_schema(["orders"])`.
   - `read_tools` trả về DDL của `orders`, trong đó có cột `ord_st_cd TEXT NOT NULL CHECK (ord_st_cd IN ('PENDING', 'SHIPPED', 'DELIVERED', 'CANCELLED'))`.
3. **Lần thử 2 (`retry_count = 1`):**
   - `sql_agent` viết lại SQL dùng đúng `ord_st_cd`:
     ```sql
     SELECT ord_st_cd, COUNT(*) AS order_count, ROUND(SUM(total_amt), 2) AS total_revenue
     FROM orders
     GROUP BY ord_st_cd
     ORDER BY total_revenue DESC;
     ```
   - `execute_read_sql` thành công → trả bảng 4 trạng thái → `sql_agent` tổng hợp kết quả tự nhiên cho người dùng.

### 5.3. Bounded Autonomy — Vì sao bắt buộc giới hạn `max_retries = 3`?
Nếu không có giới hạn:
- Khi gặp yêu cầu bất khả thi (ví dụ người dùng hỏi cột hoàn toàn không tồn tại trong DB như *"tổng phí bảo hiểm"*), Agent có thể rơi vào vòng lặp vô tận (gọi sai → sửa sai → gọi sai mãi) đốt sạch quota Gemini và làm treo phiên SSE.
- **Quy tắc trạng thái trong QueryGuard:**
  - Đầu mỗi turn mới từ người dùng: reset `retry_count = 0`.
  - Mỗi lần `execute_read_sql` thất bại (lỗi SQLite hoặc bị guardrail từ chối): `retry_count += 1`.
  - Khi `retry_count >= 3`: conditional edge không quay lại `sql_agent` để gọi tool nữa mà chuyển sang `retry_exhausted_respond` (hoặc gỡ tools khỏi LLM ở bước cuối) để **thoát mềm** và giải thích rõ nguyên nhân thất bại cho người dùng (`FR-08`).
  - Ngoài ra luôn đặt `recursion_limit` ở tầng LangGraph (ví dụ `config={"recursion_limit": 20}`) như một chốt chặn an toàn thứ hai.

---

## 6. Pattern 4: Human-in-the-Loop (HITL) Governance & State Editing (FR-09, FR-10)

Đây là kỹ thuật nâng cao nhất và là điểm nhấn kiến trúc của LangGraph trong dự án này.

### 6.1. Cơ chế tạm dừng & hồi sinh Graph (Pause & Resume)
Trong một web server truyền thống, HTTP request không thể "treo" chờ người dùng suy nghĩ trong 5 phút. LangGraph giải quyết bài toán này nhờ kết hợp **Breakpoint + Checkpointer**:

1. Khi biên dịch đồ thị:
   ```python
   graph = builder.compile(
       checkpointer=checkpointer,
       interrupt_before=["write_tools"],
   )
   ```
2. Khi `sql_agent` sinh ra `AIMessage` gọi `execute_write_sql`, conditional edge định tuyến tới `write_tools`.
3. **Ngay trước khi vào `write_tools`**, LangGraph:
   - Lưu toàn bộ `AgentState` hiện tại (bao gồm `AIMessage` chứa `tool_calls`) vào SQLite Checkpointer gắn với `thread_id`.
   - **Dừng luồng thực thi ngay lập tức** và trả quyền kiểm soát về FastAPI.
4. FastAPI kiểm tra snapshot (`state = await graph.aget_state(config)`): thấy `state.next == ("write_tools",)` → phát SSE event `hitl_interrupt` kèm câu SQL đề xuất xuống Frontend, rồi **đóng kết nối SSE thứ nhất** một cách sạch sẽ.
5. Frontend hiện `ApprovalCard` (viền amber `--color-warn`). Khi người dùng bấm một trong 3 nút, Frontend mở một SSE request mới tới `POST /api/chat/resume`.

### 6.2. So sánh 2 cơ chế HITL trong LangGraph 1.x

| Cơ chế | Cách hoạt động | Ưu / Nhược điểm với QueryGuard |
| :--- | :--- | :--- |
| **`interrupt_before=["write_tools"]`** *(Static Breakpoint + `aupdate_state`)* | Dừng trước khi vào node `write_tools`; resume bằng `graph.astream(None, config)`. | **Khớp trực tiếp `PRD.md` FR-09**, đơn giản, dễ test state snapshot (`state.next`), dễ sửa `AIMessage` bằng `aupdate_state`. |
| **`langgraph.types.interrupt(payload)`** *(Dynamic Interrupt + `Command(resume=...)`)* | Gọi `interrupt(...)` ngay trong thân node; resume bằng `Command(resume=decision)`. | Rất linh hoạt cho multi-interrupt trong cùng 1 node, nhưng node sẽ **chạy lại từ đầu** khi resume (cần idempotent cẩn thận trước dòng `interrupt()`). |

→ **Đề xuất cho QueryGuard:** Sử dụng **`interrupt_before=["write_tools"]`** (đúng yêu cầu PRD FR-09) kết hợp `graph.aget_state(config)` và `graph.aupdate_state(...)`.

### 6.3. Xử lý chính xác 3 hành động trong `POST /api/chat/resume`

```mermaid
sequenceDiagram
    actor User as Operations Manager
    participant UI as React ApprovalCard
    participant API as FastAPI SSE
    participant LG as LangGraph + Checkpointer
    participant DB as business.db (SQLite)

    User->>UI: "Cancel order #102 for Nguyen Van A"
    UI->>API: POST /api/chat/stream (thread_id)
    API->>LG: astream(user_msg, config)
    LG-->>API: thinking_step (router, list_tables, schema)
    LG-->>API: PAUSED before write_tools (saved checkpoint)
    API-->>UI: SSE event hitl_interrupt (SQL preview)
    UI-->>User: Render ApprovalCard (Approve / Edit / Reject)

    alt Branch 1: Approve
        User->>UI: Click Approve
        UI->>API: POST /api/chat/resume (action=approve)
        API->>LG: astream(None, config)
        LG->>DB: Execute UPDATE orders SET ord_st_cd='CANCELLED' WHERE ord_id=102
        DB-->>LG: 1 row affected
        LG-->>API: ToolMessage -> sql_agent final confirmation
        API-->>UI: SSE answer_delta + done
    else Branch 2: Edit & Approve
        User->>UI: Edit SQL & Click Run Edited SQL
        UI->>API: POST /api/chat/resume (action=edit_approve, editedSql)
        API->>API: Validate editedSql via write SQL guardrail
        API->>LG: aupdate_state(replace AIMessage tool_call.args.sql)
        API->>LG: astream(None, config)
        LG->>DB: Execute editedSql
        DB-->>LG: rows affected
        LG-->>API: ToolMessage -> sql_agent final confirmation
        API-->>UI: SSE answer_delta + done
    else Branch 3: Reject
        User->>UI: Click Reject
        UI->>API: POST /api/chat/resume (action=reject)
        API->>LG: aupdate_state(ToolMessage rejected, as_node="write_tools")
        Note over DB: Database untouched (zero write queries)
        API->>LG: astream(None, config)
        LG-->>API: sql_agent acknowledges abort gracefully
        API-->>UI: SSE answer_delta + done
    end
```

#### Chi tiết kỹ thuật cực kỳ quan trọng khi dùng `aupdate_state`:

1. **Approve:** Không cần sửa state, chỉ gọi `graph.astream(None, config)`. LangGraph đọc checkpoint gần nhất và đi tiếp vào `write_tools`.
2. **Edit & Approve:**
   - Validate `editedSql` qua write SQL guardrail trước (nếu người dùng sửa thành `DROP TABLE customers;`, trả lỗi 400/SSE error ngay, giữ nguyên trạng thái chờ duyệt!).
   - Lấy `last_ai_msg = state.values["messages"][-1]`. Tạo một `AIMessage` mới **giữ nguyên `id=last_ai_msg.id`**, copy toàn bộ `tool_calls` nhưng thay `args["sql"] = editedSql`.
   - Gọi `await graph.aupdate_state(config, {"messages": [updated_ai_msg]})`. Nhờ reducer `add_messages`, message cũ bị thay thế tại chỗ (không bị nhân đôi).
   - Gọi `graph.astream(None, config)` → `write_tools` thực thi đúng câu SQL đã chỉnh sửa.
3. **Reject:**
   - **Tuyệt đối không** xóa `AIMessage` hay bỏ qua `tool_call_id` — vì Gemini yêu cầu mọi `AIMessage` có `tool_calls` bắt buộc phải có `ToolMessage` tương ứng khớp đúng `tool_call_id`, nếu thiếu API sẽ báo lỗi `400`.
   - Ta tạo `ToolMessage(tool_call_id=tc["id"], name="execute_write_sql", content="REJECTED_BY_USER: The operator aborted this write operation. The database was not modified.")`.
   - Gọi `await graph.aupdate_state(config, {"messages": [rejection_tool_msg]}, as_node="write_tools")`. Tham số **`as_node="write_tools"`** báo cho LangGraph biết: *"coi như node `write_tools` đã hoàn tất với output này"* → con trỏ `next` tự động chuyển sang `sql_agent` mà **không hề gọi hàm Python thực thi SQL**!
   - Gọi `graph.astream(None, config)` → `sql_agent` đọc `ToolMessage` từ chối và trả lời lịch sự xác nhận thao tác phá hủy đã được hủy bỏ (`TC-04`).

---

## 7. Pattern 5: Memory, Checkpointing & Thread Persistence (FR-13)

### 7.1. Short-Term Memory (Thread-level) vs Long-Term Memory
- **Thread-level Memory (Checkpointer):** Lưu toàn bộ lịch sử và state của một cuộc hội thoại được định danh bởi `thread_id` (ví dụ `thr_a1b2c3d4`). Hỗ trợ hỏi đáp nhiều lượt có ngữ cảnh (*"Top 3 khách hàng VIP?"* → *"Lọc riêng những đơn đã giao của người đứng đầu"*), cũng như hồi phục lại các phiên đang bị tạm dừng ở HITL.
- **Cross-thread Memory (Store):** Lưu sở thích cá nhân xuyên suốt nhiều thread khác nhau — **nằm ngoài phạm vi MVP** của QueryGuard (`PRD.md` Section 1.3).

### 7.2. Tách biệt bắt buộc: `data/business.db` vs `data/checkpoints.db`
Một sai lầm kiến trúc phổ biến là lưu bảng LangGraph checkpoints vào chung file SQLite dữ liệu nghiệp vụ (`data/business.db`). Trong QueryGuard, ta **bắt buộc tách thành 2 file riêng**:

- `data/business.db` — Dữ liệu e-commerce (4 bảng `customers`, `products`, `orders`, `order_items`), chịu sự kiểm soát của `make seed` / `make seed-reset` và bị Agent truy vấn.
- `data/checkpoints.db` — Do `AsyncSqliteSaver` (`langgraph-checkpoint-sqlite`) quản lý hoàn toàn (chứa các bảng nội bộ `checkpoints`, `writes`).

**Lý do tách biệt:**
1. `list_tables` chỉ thấy đúng 4 bảng nghiệp vụ, không bị rò rỉ bảng `checkpoints` vào ngữ cảnh của LLM.
2. LLM không bao giờ có nguy cơ đọc hoặc sửa state checkpoint của chính mình qua SQL.
3. Chạy `make seed-reset` để làm mới dữ liệu demo sẽ không làm mất lịch sử hội thoại và checkpoints (và ngược lại).

### 7.3. Đồng bộ với Frontend sau khi Reload
Hiện Frontend đã lưu lịch sử hiển thị ở `localStorage` ([storage.ts](file:///home/levion/Documents/projects/langgraph-sql-operator/frontend/src/lib/storage.ts)). Khi nối sang chế độ `Live API`, ta có thể bổ sung `GET /api/threads/{thread_id}` đọc từ `graph.aget_state(config)` để xác nhận nguồn sự thật duy nhất (Source of Truth) cho trạng thái `pendingInterrupt` đang treo trên server.

---

## 8. Pattern 6: Real-Time Streaming Observability qua SSE (FR-11, NFR-01)

### 8.1. Vì sao chọn `POST` SSE thay vì WebSocket hay REST thường?
- **REST thường:** Chờ toàn bộ vòng lặp Agent chạy xong (5–15 giây) mới trả JSON → vi phạm nghiêm trọng `NFR-01` (`TTFE <= 1.5s`) và người dùng không thấy Thinking Steps.
- **WebSocket:** Hai chiều full-duplex nhưng đòi hỏi quản lý kết nối stateful phức tạp, heartbeat, reconnect thủ công.
- **SSE qua `POST` (`sse-starlette` + `@microsoft/fetch-event-source`):**
  - Một chiều từ server → client qua HTTP chuẩn, cực kỳ khớp với luồng chạy Agent (client gửi 1 prompt hoặc 1 HITL decision → server stream chuỗi sự kiện cho tới khi `done` hoặc `hitl_interrupt`).
  - Dùng `POST` cho phép gửi payload JSON sạch sẽ (prompt dài, `editedSql`, `thread_id`) thay vì nhét vào URL query string như `EventSource` gốc của trình duyệt.
  - Tự động tích hợp `AbortController` khi user bấm nút **Stop** hoặc đổi thread.

### 8.2. Ánh xạ LangGraph Stream → Contract `AgentStreamEvent` của Frontend

Frontend trong [types.ts](file:///home/levion/Documents/projects/langgraph-sql-operator/frontend/src/lib/types.ts) đã khóa sẵn union `AgentStreamEvent`. Khi Backend dùng `graph.astream(..., stream_mode=["updates", "messages"])`, ta dịch từng sự kiện sang đúng hợp đồng SSE:

| Sự kiện từ LangGraph Runtime | SSE Event phát về Frontend | Vị trí hiển thị trên Emerald Studio UI |
| :--- | :--- | :--- |
| Node `intent_router` hoàn tất | `thinking_step` (`node="intent_router"`, `status="done"`) | Collapsible `ThinkingSteps` + Tab `Graph Trace` |
| Node `read_tools` chạy `list_tables` / `get_table_schema` | `thinking_step` (`node="list_tables"` / `"get_table_schema"`) | Collapsible `ThinkingSteps` + Tab `Graph Trace` |
| `sql_agent` đề xuất câu SQL (read/write) | `sql_generated` (`sqlMeta: { sql, kind, attempt, maxAttempts, status }`) | Tab `SQL Query` |
| `execute_read_sql` gặp lỗi SQLite (`retry < 3`) | `thinking_step` (`status="warn"`, `errorMessage=...`) + `sql_generated` (`status="error"`) | Highlight màu amber (`--color-warn`) trong `ThinkingSteps` & `Graph Trace` |
| `execute_read_sql` thành công | `sql_result` (`columns`, `rows`, `rowCount`, `executionMs`) | Tự động mở Tab `Data Grid` (`SqlResultTable`) |
| Graph dừng tại `interrupt_before=["write_tools"]` | `thinking_step` (`node="hitl_gate"`, `status="warn"`) + `hitl_interrupt` | Inline `ApprovalCard` trong `ChatPane` |
| Token text từ `chitchat_respond` hoặc `sql_agent` (final answer, không có `tool_calls`) | `answer_delta` (`delta: "..."`) | Stream mượt vào `MessageBubble` (`react-markdown`) |
| Graph chạm `END` | `done` | Kết thúc stream, chuyển `runState` về `idle` |
| Lỗi hệ thống / thiếu `GOOGLE_API_KEY` | `error` (`message: "..."`) | Banner `--color-error` an toàn (không rò rỉ stack trace/secret) |

### 8.3. Đảm bảo `TTFE <= 1.5s` (NFR-01) và xử lý Client Disconnect
- Phát ngay sự kiện `thinking_step` đầu tiên (`"Analyzing request intent..."`) trước hoặc ngay khi vào `intent_router` để trình duyệt nhận byte đầu tiên trong vài chục mili-giây.
- Trong async generator của SSE endpoint, kiểm tra `await request.is_disconnected()` giữa các chunk để hủy vòng lặp LangGraph kịp thời khi người dùng bấm **Stop**, tránh gọi LLM lãng phí.

---

## 9. Pattern 7: Tracing, Auditing & Testing cho AI Agent (NFR-03)

### 9.1. LangSmith Observability
Khi chạy một Agent đa bước, console log truyền thống rất khó lần ngược prompt nào đã sinh ra `tool_call` sai. **LangSmith** tự động ghi nhận cây thực thi (Run Tree) của LangGraph:
- Thời gian (latency) của từng node (`intent_router`, `sql_agent`, `read_tools`, `write_tools`).
- Số lượng input/output tokens và chi phí ước tính cho mỗi lần gọi Gemini.
- Chính xác các message đã gửi vào LLM trước và sau vòng lặp self-correction.
- **Điểm cần lưu ý trong codebase này (`AGENTS.md` Section 5):** `Settings` đọc `LANGSMITH_*` vào thuộc tính Python, nhưng SDK `langsmith` đọc trực tiếp từ `os.environ`. Do đó khi khởi tạo runtime agent, ta phải đồng bộ tường minh vào `os.environ` nếu `settings.langsmith_enabled` là `True` (và không bao giờ log giá trị `LANGSMITH_API_KEY`).

### 9.2. Chiến lược kiểm thử AI Agent (2 tầng tách biệt)

AI Agent có tính bất định (*non-deterministic*) ở phần LLM, nên không thể chỉ test thủ công hoặc gọi API thật trong CI:

1. **Tầng 1 — Automated Unit & Integration Tests (Zero-Secret, Deterministic):**
   - Dùng một **Fake/Scripted ChatModel** (kế thừa `BaseChatModel` hoặc mock có kiểm soát) trả về các `RouteDecision` và `AIMessage(tool_calls=[...])` xác định trước.
   - Chạy **đồ thị LangGraph thật + SQLite DB thật trong `tmp_path` + `AsyncSqliteSaver` thật trong `tmp_path`**.
   - Kiểm chứng 100% logic cốt lõi:
     - Chitchat không gọi DB tools.
     - SQL Guardrail chặn `DROP`/`UPDATE`/multi-statement trong `execute_read_sql`.
     - Reflection loop tự thử lại đúng và dừng cứng tại `retry_count == 3`.
     - `interrupt_before` thực sự đóng băng trước `write_tools`; nhánh **Approve** sửa DB, nhánh **Edit & Approve** chạy SQL đã sửa, nhánh **Reject** giữ nguyên DB.
     - Checkpoint persist qua nhiều lượt gọi với cùng `thread_id`.
2. **Tầng 2 — Live Acceptance Evaluation (`TC-01`..`TC-04`):**
   - Chạy với `GOOGLE_API_KEY` thật (`gemini-2.5-flash`) trên `data/business.db` đã seed, xác nhận 4 kịch bản `PRD.md` và đối chiếu trace trên LangSmith.

---

## 10. Rủi ro thực tế, Edge Cases & Đề xuất cấu trúc triển khai Backend

### 10.1. Checklist các Edge Cases dễ gặp khi code LangGraph + Gemini

| Rủi ro / Edge Case | Hậu quả nếu bỏ qua | Cách phòng tránh trong thiết kế |
| :--- | :--- | :--- |
| **Parallel Tool Calls từ Gemini** | LLM có thể gọi đồng thời `execute_read_sql` và `execute_write_sql` trong cùng 1 `AIMessage`. | Kiểm tra trong conditional edge: nếu có bất kỳ tool call nào là `execute_write_sql`, tách hoặc chỉ cho phép xử lý đúng routing/guard, nhắc trong system prompt không gộp read & write trong 1 bước. |
| **Sai `tool_call_id` khi Reject HITL** | Gemini trả HTTP 400 (`function response mismatch`). | Đọc chính xác `tool_call["id"]` từ `state.values["messages"][-1].tool_calls` khi tạo `ToolMessage` từ chối. |
| **Tràn Context Window do bảng lớn** | Câu `SELECT *` trả hàng nghìn dòng làm LLM chậm/lỗi. | Cắt trần dữ liệu đưa vào `ToolMessage` (ví dụ preview tối đa 50 dòng cho LLM, trong khi vẫn gửi tối đa 200 dòng cho `Data Grid` của UI kèm cờ `truncated`). |
| **Blocking Event Loop trong FastAPI** | Chạy `sqlite3` đồng bộ trực tiếp trong `async def` SSE có thể chặn các request khác. | Bọc thao tác SQLite ngắn qua `asyncio.to_thread(...)` trong các node async và dùng `AsyncSqliteSaver` cho checkpointer. |
| **Thiếu `GOOGLE_API_KEY` khi bật `Live API`** | 500 Internal Server Error thô. | Kiểm tra `settings.llm_configured` ở đầu endpoint `/api/chat/stream` và trả SSE `error` event thân thiện (`503` hoặc message rõ ràng), vẫn giữ **zero-secret boot** cho `/api/health` và test suite. |
| **Streaming lẫn Token trung gian** | Text suy nghĩ nháp hoặc output của `intent_router` bị bắn nhầm vào `MessageBubble`. | Chỉ emit `answer_delta` cho các token đến từ node `chitchat_respond`, `retry_exhausted_respond`, hoặc `sql_agent` khi không sinh `tool_calls` (lọc theo `metadata["langgraph_node"]`). |

### 10.2. Đề xuất kiến trúc module Backend cho giai đoạn kế tiếp

```text
backend/app/
├── core/
│   ├── config.py             # (Đã có) + bổ sung checkpoint_db_path, max_sql_retries=3
│   └── observability.py      # (Mới) Propagate LANGSMITH_* env an toàn từ Settings
├── db/
│   ├── connection.py         # (Đã có) connect_read_only (mode=ro), connect_read_write
│   ├── schema.py             # (Đã có) SCHEMA_SQL, list_table_names, inspect_table
│   ├── seed.py               # (Đã có) Deterministic seed cho TC-01..TC-04
│   ├── guardrails.py         # (Mới) Validate read-only SQL & safe write SQL
│   └── executor.py           # (Mới) execute_read_query, execute_write_query (có timing & row cap)
├── agent/
│   ├── state.py              # (Mới) AgentState + reducers
│   ├── prompts.py            # (Mới) System prompts cho Router, SQL Agent, Chitchat
│   ├── tools.py              # (Mới) 4 decoupled tools: list_tables, get_table_schema, execute_read_sql, execute_write_sql
│   ├── nodes.py              # (Mới) intent_router, chitchat_respond, sql_agent, read_tools, write_tools, retry_exhausted
│   └── graph.py              # (Mới) build_agent_graph(settings, checkpointer) với interrupt_before=["write_tools"]
└── api/
    ├── health.py             # (Đã có) GET /api/health
    ├── schema.py             # (Mới) GET /api/schema -> SchemaTable[] khớp FE
    └── chat.py               # (Mới) POST /api/chat/stream, POST /api/chat/resume, GET /api/threads/{thread_id}
```

---

### Tài liệu liên quan trong kho mã nguồn
- Yêu cầu sản phẩm & TC-01..TC-04: [`PRD.md`](../PRD.md)
- Hệ thống thiết kế Emerald Studio: [`DESIGN.md`](../DESIGN.md)
- Quy chuẩn kỹ thuật & bảo mật: [`AGENTS.md`](../AGENTS.md)
- Hợp đồng SSE & Transport phía Frontend: [`frontend/src/lib/types.ts`](../frontend/src/lib/types.ts), [`frontend/src/lib/transport.ts`](../frontend/src/lib/transport.ts)
