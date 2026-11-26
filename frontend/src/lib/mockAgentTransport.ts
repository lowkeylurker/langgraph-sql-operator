import { SCHEMA_CATALOG } from "./schemaCatalog";
import type { AgentTransport } from "./transport";
import type { AgentStreamEvent, HitlInterrupt } from "./types";

interface MockOptions {
  stepDelayMs?: number;
}

const pendingInterrupts = new Map<string, HitlInterrupt>();

function waitAbortable(ms: number, signal: AbortSignal): Promise<void> {
  if (ms <= 0) {
    return signal.aborted ? Promise.reject(new DOMException("Aborted", "AbortError")) : Promise.resolve();
  }
  return new Promise((resolve, reject) => {
    if (signal.aborted) {
      reject(new DOMException("Aborted", "AbortError"));
      return;
    }
    const timer = window.setTimeout(() => {
      signal.removeEventListener("abort", onAbort);
      resolve();
    }, ms);
    const onAbort = () => {
      window.clearTimeout(timer);
      reject(new DOMException("Aborted", "AbortError"));
    };
    signal.addEventListener("abort", onAbort, { once: true });
  });
}

function makeStepId(prefix: string): string {
  return `${prefix}_${Math.random().toString(36).slice(2, 8)}`;
}

async function emitStep(
  onEvent: (event: AgentStreamEvent) => void,
  signal: AbortSignal,
  delayMs: number,
  step: Omit<Extract<AgentStreamEvent, { type: "thinking_step" }>["step"], "timestamp">,
): Promise<void> {
  await waitAbortable(delayMs, signal);
  onEvent({
    type: "thinking_step",
    step: { ...step, timestamp: Date.now() },
  });
}

function isDatabasePrompt(lowerPrompt: string): boolean {
  const keywords = [
    "sql",
    "order",
    "customer",
    "product",
    "revenue",
    "vip",
    "table",
    "cancel",
    "delete",
    "update",
    "status",
    "spending",
    "ho chi minh",
    "top",
    "select",
    "db",
  ];
  return keywords.some((kw) => lowerPrompt.includes(kw));
}

export function createMockAgentTransport(options: MockOptions = {}): AgentTransport {
  const delay = options.stepDelayMs ?? 180;

  return {
    mode: "demo",

    async getSchemaCatalog() {
      return SCHEMA_CATALOG;
    },

    async streamTurn({ prompt, signal, onEvent }) {
      const lower = prompt.toLowerCase();

      if (!isDatabasePrompt(lower)) {
        await emitStep(onEvent, signal, delay, {
          id: makeStepId("router"),
          node: "intent_router",
          label: "Classified intent as chitchat_or_out_of_scope",
          status: "done",
          detail: "Responding directly without invoking database tools.",
        });
        await waitAbortable(delay, signal);
        onEvent({
          type: "answer_delta",
          delta:
            "I am **QueryGuard**, your autonomous Text-to-SQL and database operations assistant.\n\nAsk me to query customer revenue, analyze order statuses, or propose safe data updates backed by Human-in-the-Loop approval.",
        });
        onEvent({ type: "done" });
        return;
      }

      await emitStep(onEvent, signal, delay, {
        id: makeStepId("router"),
        node: "intent_router",
        label: "Classified intent as database_task",
        status: "done",
      });

      await emitStep(onEvent, signal, delay, {
        id: makeStepId("list"),
        node: "list_tables",
        label: "Listed database tables: customers, products, orders, order_items",
        status: "done",
      });

      // TC-03: Cancel order #102 (HITL write)
      if (lower.includes("102") || (lower.includes("cancel") && lower.includes("order"))) {
        const sql = "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;";
        await emitStep(onEvent, signal, delay, {
          id: makeStepId("schema"),
          node: "get_table_schema",
          label: "Inspected schema for customers, orders (column ord_st_cd)",
          status: "done",
        });

        onEvent({
          type: "sql_generated",
          sqlMeta: { sql, kind: "write", attempt: 1, maxAttempts: 3, status: "pending" },
        });

        const interrupt: HitlInterrupt = {
          interruptId: makeStepId("hitl"),
          toolName: "execute_write_sql",
          sql,
          summary: "Update order #102 (Nguyen Van A) status from PENDING to CANCELLED.",
        };
        pendingInterrupts.set(interrupt.interruptId, interrupt);

        await emitStep(onEvent, signal, delay, {
          id: makeStepId("gate"),
          node: "hitl_gate",
          label: "Paused execution before execute_write_sql (interrupt_before)",
          status: "warn",
          sql,
        });
        onEvent({ type: "hitl_interrupt", interrupt });
        return;
      }

      // TC-04: Delete orders for customer ID 5 (HITL destructive write)
      if (lower.includes("delete") || lower.includes("customer id 5") || lower.includes("cust_id = 5")) {
        const sql = "DELETE FROM orders WHERE cust_id = 5;";
        await emitStep(onEvent, signal, delay, {
          id: makeStepId("schema"),
          node: "get_table_schema",
          label: "Inspected schema for orders (ON DELETE CASCADE on order_items)",
          status: "done",
        });

        onEvent({
          type: "sql_generated",
          sqlMeta: { sql, kind: "write", attempt: 1, maxAttempts: 3, status: "pending" },
        });

        const interrupt: HitlInterrupt = {
          interruptId: makeStepId("hitl"),
          toolName: "execute_write_sql",
          sql,
          summary: "Delete all order records belonging to customer ID 5 (Hoang Minh Tuan).",
        };
        pendingInterrupts.set(interrupt.interruptId, interrupt);

        await emitStep(onEvent, signal, delay, {
          id: makeStepId("gate"),
          node: "hitl_gate",
          label: "Paused execution before execute_write_sql (destructive DELETE)",
          status: "warn",
          sql,
        });
        onEvent({ type: "hitl_interrupt", interrupt });
        return;
      }

      // TC-02: Revenue by order status (demonstrates self-correction loop)
      if (lower.includes("status") || lower.includes("revenue") || lower.includes("grouped")) {
        const faultySql =
          "SELECT status, COUNT(*) AS order_count, ROUND(SUM(total_amt), 2) AS total_revenue FROM orders GROUP BY status;";
        onEvent({
          type: "sql_generated",
          sqlMeta: {
            sql: faultySql,
            kind: "read",
            attempt: 1,
            maxAttempts: 3,
            status: "error",
          },
        });

        await emitStep(onEvent, signal, delay, {
          id: makeStepId("err1"),
          node: "execute_read_sql",
          label: "Attempt 1 failed — self-correction triggered (1/3)",
          status: "warn",
          sql: faultySql,
          errorMessage: "sqlite3.OperationalError: no such column: status",
        });

        await emitStep(onEvent, signal, delay, {
          id: makeStepId("schema"),
          node: "get_table_schema",
          label: "Fetched DDL for orders — discovered abbreviated column ord_st_cd",
          status: "done",
        });

        const correctedSql =
          "SELECT ord_st_cd, COUNT(*) AS order_count, ROUND(SUM(total_amt), 2) AS total_revenue\nFROM orders\nGROUP BY ord_st_cd\nORDER BY total_revenue DESC;";
        onEvent({
          type: "sql_generated",
          sqlMeta: {
            sql: correctedSql,
            kind: "read",
            attempt: 2,
            maxAttempts: 3,
            status: "executed",
          },
        });

        await emitStep(onEvent, signal, delay, {
          id: makeStepId("ok2"),
          node: "execute_read_sql",
          label: "Attempt 2 succeeded using ord_st_cd (4 rows)",
          status: "done",
          sql: correctedSql,
        });

        onEvent({
          type: "sql_result",
          result: {
            columns: ["ord_st_cd", "order_count", "total_revenue"],
            rows: [
              { ord_st_cd: "DELIVERED", order_count: 8, total_revenue: 16734.0 },
              { ord_st_cd: "SHIPPED", order_count: 3, total_revenue: 1844.0 },
              { ord_st_cd: "PENDING", order_count: 2, total_revenue: 935.0 },
              { ord_st_cd: "CANCELLED", order_count: 2, total_revenue: 607.0 },
            ],
            rowCount: 4,
            executionMs: 3.4,
          },
        });

        onEvent({
          type: "answer_delta",
          delta:
            "After recovering from an initial `status` column mismatch by inspecting `orders` schema (`ord_st_cd`), here is the total revenue grouped by order status:\n\n- **DELIVERED:** $16,734.00 across 8 orders\n- **SHIPPED:** $1,844.00 across 3 orders\n- **PENDING:** $935.00 across 2 orders\n- **CANCELLED:** $607.00 across 2 orders",
        });
        onEvent({ type: "done" });
        return;
      }

      // TC-01 / Default Read Query: Top 3 VIP customers in Ho Chi Minh City
      await emitStep(onEvent, signal, delay, {
        id: makeStepId("schema"),
        node: "get_table_schema",
        label: "Inspected schemas for customers, orders, order_items, products",
        status: "done",
      });

      const joinSql =
        "SELECT c.full_name, c.tier_level, c.city,\n  ROUND(SUM(oi.subtotal), 2) AS total_spent,\n  GROUP_CONCAT(DISTINCT p.prod_name) AS products_purchased\nFROM customers c\nJOIN orders o ON o.cust_id = c.cust_id\nJOIN order_items oi ON oi.ord_id = o.ord_id\nJOIN products p ON p.prod_id = oi.prod_id\nWHERE c.city = 'Ho Chi Minh City' AND c.tier_level = 'VIP'\nGROUP BY c.cust_id, c.full_name, c.tier_level, c.city\nORDER BY total_spent DESC\nLIMIT 3;";

      onEvent({
        type: "sql_generated",
        sqlMeta: {
          sql: joinSql,
          kind: "read",
          attempt: 1,
          maxAttempts: 3,
          status: "executed",
        },
      });

      await emitStep(onEvent, signal, delay, {
        id: makeStepId("exec"),
        node: "execute_read_sql",
        label: "Executed 4-table JOIN query in read-only mode (3 rows)",
        status: "done",
        sql: joinSql,
      });

      onEvent({
        type: "sql_result",
        result: {
          columns: ["full_name", "tier_level", "city", "total_spent", "products_purchased"],
          rows: [
            {
              full_name: "Tran Thi Bich",
              tier_level: "VIP",
              city: "Ho Chi Minh City",
              total_spent: 6639.0,
              products_purchased:
                "MacBook Pro 14 M4, Dell UltraSharp 27 4K, Herman Miller Sayl Chair, Sony WH-1000XM5, CalDigit TS4 Thunderbolt Dock",
            },
            {
              full_name: "Le Quang Huy",
              tier_level: "VIP",
              city: "Ho Chi Minh City",
              total_spent: 2953.0,
              products_purchased:
                "Dell UltraSharp 27 4K, CalDigit TS4 Thunderbolt Dock, Samsung 990 Pro 2TB NVMe, iPad Air M2 256GB, Keychron Q1 Pro Mechanical Keyboard",
            },
            {
              full_name: "Nguyen Van A",
              tier_level: "VIP",
              city: "Ho Chi Minh City",
              total_spent: 2326.0,
              products_purchased:
                "MacBook Pro 14 M4, Logitech MX Master 3S, Keychron Q1 Pro Mechanical Keyboard, Anker 737 Power Bank",
            },
          ],
          rowCount: 3,
          executionMs: 4.1,
        },
      });

      onEvent({
        type: "answer_delta",
        delta:
          "Top 3 **VIP** customers in **Ho Chi Minh City** by total spending:\n\n1. **Tran Thi Bich** — **$6,639.00** (MacBook Pro 14 M4, Dell UltraSharp 27 4K, Herman Miller Sayl Chair, Sony WH-1000XM5, CalDigit TS4)\n2. **Le Quang Huy** — **$2,953.00** (Dell UltraSharp 27 4K, CalDigit TS4, Samsung 990 Pro 2TB, iPad Air M2, Keychron Q1 Pro)\n3. **Nguyen Van A** — **$2,326.00** (MacBook Pro 14 M4, Logitech MX Master 3S, Keychron Q1 Pro, Anker 737 Power Bank)",
      });
      onEvent({ type: "done" });
    },

    async resumeInterrupt({ interruptId, decision, signal, onEvent }) {
      const original = pendingInterrupts.get(interruptId);
      const baseSql =
        original?.sql ?? "UPDATE orders SET ord_st_cd = 'CANCELLED' WHERE ord_id = 102;";
      pendingInterrupts.delete(interruptId);

      if (decision.action === "reject") {
        onEvent({
          type: "sql_generated",
          sqlMeta: {
            sql: baseSql,
            kind: "write",
            attempt: 1,
            maxAttempts: 3,
            status: "aborted",
          },
        });
        await emitStep(onEvent, signal, delay, {
          id: makeStepId("reject"),
          node: "hitl_gate",
          label: "Write operation rejected by operator — database untouched",
          status: "error",
          detail: decision.reason,
        });
        onEvent({
          type: "answer_delta",
          delta:
            "Operation **aborted** as requested. No rows were modified and the database remains untouched.",
        });
        onEvent({ type: "done" });
        return;
      }

      const finalSql = decision.action === "edit_approve" ? decision.editedSql : baseSql;
      onEvent({
        type: "sql_generated",
        sqlMeta: {
          sql: finalSql,
          kind: "write",
          attempt: 1,
          maxAttempts: 3,
          status: "executed",
        },
      });
      await emitStep(onEvent, signal, delay, {
        id: makeStepId("write"),
        node: "execute_write_sql",
        label:
          decision.action === "edit_approve"
            ? "Executed operator-edited SQL statement after HITL approval"
            : "Executed approved SQL write statement",
        status: "done",
        sql: finalSql,
      });

      onEvent({
        type: "answer_delta",
        delta:
          decision.action === "edit_approve"
            ? `Executed your edited SQL statement successfully:\n\n\`\`\`sql\n${finalSql}\n\`\`\``
            : `Approved and executed:\n\n\`\`\`sql\n${finalSql}\n\`\`\`\n\nDatabase records updated cleanly.`,
      });
      onEvent({ type: "done" });
    },
  };
}
