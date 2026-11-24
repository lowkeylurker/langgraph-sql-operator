# PRODUCT REQUIREMENTS DOCUMENT (PRD)
**Project Name:** QueryGuard (`langgraph-sql-operator`) — Autonomous Text-to-SQL & Database Action Agent  
**Version:** 1.0 (MVP Demo)  
**Status:** Ready for Development  
**Stakeholders:** Technical Mentor, Software Engineer (Developer), Simulated End-Users (Data Analyst / Operations Manager)  

---

## 1. Product Overview & Context

### 1.1. Problem Statement
In daily business operations, managers and operations staff frequently need to retrieve business metrics or execute rapid data updates (such as cancelling orders or updating customer tiers) without possessing proficiency in SQL.

Traditional Text-to-SQL solutions (relying on a single LLM prompt-response call) consistently fail in production environments due to three critical flaws:
1. **Schema Hallucination:** The LLM fabricates table or column names that do not exist in the underlying database.
2. **Lack of Self-Recovery:** When a generated SQL query throws a syntax or logical error, the application crashes or returns a raw error instead of inspecting the traceback and correcting the query.
3. **Data Integrity & Security Risks:** Granting an AI unrestricted execution rights for data-mutating operations (`UPDATE`, `DELETE`) without human oversight introduces severe operational risks.

### 1.2. Product Goals
Build a Full-stack Web Application (FastAPI + React) demonstrating a **controlled, autonomous AI Agent architecture** powered by **LangGraph** and **LangChain**. The system resolves the aforementioned flaws through:
* **Autonomous Schema Discovery:** The agent dynamically inspects database tables and schemas prior to formulating SQL queries.
* **Self-Correction Loop (Reflection):** The agent reads SQLite error messages and iteratively rewrites faulty queries (up to a strict retry limit).
* **Human-in-the-Loop (HITL) Governance:** Execution freezes automatically before any write/delete operation, requiring explicit user confirmation via the UI.
* **Real-Time Reasoning Observability:** Transparently streams intermediate thought processes, executed SQL statements, and graph state transitions to the user interface.

### 1.3. Scope
* **In-Scope:**
  * Conversational Web UI supporting real-time Server-Sent Events (SSE) streaming.
  * Integration with a mock relational database (SQLite e-commerce dataset comprising 4 normalized tables).
  * Persistent conversation history and graph state checkpointing mapped by `thread_id`.
  * Interactive HITL approval workflow (Approve / Reject / Edit SQL) for data-mutating tools.
* **Out-of-Scope:**
  * Complex enterprise authentication and authorization (OAuth2, SSO, JWT).
  * Multi-database federation or unstructured document retrieval (RAG / Vector DB).
  * Automated data visualization charting (output is scoped to structured HTML tables and natural language summaries).

---

## 2. User Personas & Use Cases

| Persona | Description | Core Needs |
| :--- | :--- | :--- |
| **Operations Manager** *(Primary User)* | E-commerce operations lead with strong domain knowledge but no SQL expertise. | Query revenue/customer metrics in natural language; safely execute order status updates with visual confirmation. |
| **Technical Mentor** *(Evaluator)* | Software Architect / Engineering Mentor. | Validate state machine design, self-correction loops, HITL graph interruption, and checkpoint persistence. |

---

## 3. Functional Requirements

### 3.1. Intent Routing & Classification
* **FR-01:** The system must classify incoming user messages into two distinct intents using structured outputs: `chitchat_or_out_of_scope` (greetings, general questions unrelated to data) and `database_task` (requests requiring data retrieval or manipulation).
* **FR-02:** For `chitchat_or_out_of_scope`, the agent must respond directly without invoking database tools to minimize latency and token consumption.

### 3.2. Database Interaction Tools (Agent Tools)
The agent shall be equipped with four decoupled tools with strict permission boundaries:
* **FR-03 (`list_tables`):** Lists all available table names within the target database.
* **FR-04 (`get_table_schema`):** Returns the DDL schema (column names, data types, primary/foreign keys) and 3 sample rows for specified tables.
* **FR-05 (`execute_read_sql`):** Executes read-only `SELECT` queries. Must enforce programmatic guardrails blocking mutating keywords (`INSERT`, `UPDATE`, `DELETE`, `DROP`, `ALTER`).
* **FR-06 (`execute_write_sql`):** Executes data-mutating queries (`UPDATE`, `INSERT`, `DELETE`). Execution is strictly gated behind a human approval interrupt.

### 3.3. Self-Correction Loop (Reflection)
* **FR-07:** When `execute_read_sql` encounters a database exception (e.g., `OperationalError: no such column`), the system must catch the exception and feed the error traceback back into the graph state as a `ToolMessage`, enabling the agent to analyze the mistake and generate a corrected query.
* **FR-08:** The self-correction cycle must be capped at a maximum of **3 retries (`max_retries = 3`)** per user turn. If the query still fails after 3 attempts, the agent must gracefully terminate the loop and explain the failure to the user.

### 3.4. Human-in-the-Loop (HITL) Governance
* **FR-09:** Whenever the agent decides to invoke `execute_write_sql`, the LangGraph execution must automatically pause (`interrupt_before`) prior to executing the tool.
* **FR-10:** The Frontend UI must render an **Approval Card** displaying the exact SQL query queued for execution, providing three interactive actions:
  * **Approve:** Resumes graph execution, runs the SQL command, and returns the confirmation response.
  * **Reject:** Aborts execution, injects a rejection message into the graph state, and allows the agent to acknowledge the cancellation gracefully.
  * **Edit & Approve:** Allows the user to modify the raw SQL string directly in the UI before resuming execution.

### 3.5. Observability & Session Persistence
* **FR-11 (Live Thinking Steps):** During execution, the UI must stream real-time node transitions (e.g., *Inspecting database tables... $\rightarrow$ Fetching `orders` schema... $\rightarrow$ Executing query... $\rightarrow$ SQL error detected, rewriting query...*).
* **FR-12 (Structured Data Display):** Tabular query results returned by the database must be rendered as a clean, structured HTML table alongside the agent's natural language summary.
* **FR-13 (Session Persistence):** Conversation history and graph snapshots must persist across browser reloads via `thread_id`, supporting multi-turn contextual follow-up questions.

---

## 4. Mock Database Specification

To effectively test autonomous schema discovery and self-correction, the SQLite database (`business.db`) will model an **E-commerce domain** with 4 tables, intentionally utilizing abbreviated enterprise column naming conventions:

1. **`customers`**: `cust_id` (PK), `full_name`, `email`, `city`, `tier_level` (`Standard`, `Gold`, `VIP`), `created_at`.
2. **`products`**: `prod_id` (PK), `prod_name`, `category`, `unit_price`, `stock_qty`.
3. **`orders`**: `ord_id` (PK), `cust_id` (FK), `ord_date`, `ord_st_cd` *(Order Status Code: `PENDING`, `SHIPPED`, `DELIVERED`, `CANCELLED`)*, `total_amt`.
4. **`order_items`**: `item_id` (PK), `ord_id` (FK), `prod_id` (FK), `quantity`, `subtotal`.

---

## 5. Non-Functional Requirements

* **NFR-01 (Streaming Latency):** Time-to-First-Event (TTFE) via Server-Sent Events (SSE) must not exceed **1.5 seconds** under standard network conditions.
* **NFR-02 (Defense-in-Depth Security):** LLM API keys must remain strictly server-side. Additionally, `execute_read_sql` must connect to SQLite using a URI read-only connection (`file:business.db?mode=ro`) to guarantee OS/driver-level write protection.
* **NFR-03 (Execution Tracing):** Full LangGraph execution traces, token usage, and node latencies must be logged to **LangSmith** for live demonstration auditing and debugging.

---

## 6. Demo Acceptance Criteria (Live Test Cases)

The MVP demo will be considered technically complete upon passing the following four live test scenarios:

| Test ID | Scenario | Sample User Prompt | Expected System Behavior |
| :--- | :--- | :--- | :--- |
| **TC-01** | **Multi-Table Join Query** | *"Show me the top 3 VIP customers by total spending in Ho Chi Minh City and list the products they purchased."* | Agent invokes `list_tables` $\rightarrow$ `get_table_schema` $\rightarrow$ constructs a 4-table `JOIN` query $\rightarrow$ renders an accurate data table and summary. |
| **TC-02** | **SQL Self-Correction** | *"Calculate total revenue grouped by order status."* | On attempt 1, the agent may guess `status` instead of `ord_st_cd`. UI logs the SQLite error; agent inspects the schema, rewrites the query using `ord_st_cd`, and returns the correct aggregation. |
| **TC-03** | **HITL Interruption (Approve)** | *"Customer Nguyen Van A requested to cancel order #102. Update its status to CANCELLED."* | Graph freezes before executing `UPDATE`. UI displays the **Approval Card** with the exact SQL. Upon clicking **Approve**, the DB updates and the agent confirms completion. |
| **TC-04** | **HITL Interruption (Reject)** | *"Delete all order records belonging to customer ID 5."* | UI displays the **Approval Card**. User clicks **Reject**. Database records remain untouched; agent acknowledges that the destructive operation was aborted by the administrator. |