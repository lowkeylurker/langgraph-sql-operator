import type { SchemaTable } from "./types";

export const SCHEMA_CATALOG: SchemaTable[] = [
  {
    tableName: "customers",
    ddl: `CREATE TABLE customers (
  cust_id INTEGER PRIMARY KEY,
  full_name TEXT NOT NULL,
  email TEXT NOT NULL UNIQUE,
  city TEXT NOT NULL,
  tier_level TEXT NOT NULL CHECK (tier_level IN ('Standard', 'Gold', 'VIP')),
  created_at TEXT NOT NULL
);`,
    columns: [
      { name: "cust_id", type: "INTEGER", notnull: true, pk: true },
      { name: "full_name", type: "TEXT", notnull: true, pk: false },
      { name: "email", type: "TEXT", notnull: true, pk: false },
      { name: "city", type: "TEXT", notnull: true, pk: false },
      { name: "tier_level", type: "TEXT", notnull: true, pk: false, note: "Standard | Gold | VIP" },
      { name: "created_at", type: "TEXT", notnull: true, pk: false },
    ],
    sampleRows: [
      {
        cust_id: 1,
        full_name: "Nguyen Van A",
        email: "nguyenvana@example.com",
        city: "Ho Chi Minh City",
        tier_level: "VIP",
        created_at: "2025-01-15",
      },
      {
        cust_id: 2,
        full_name: "Tran Thi Bich",
        email: "tranthibich@example.com",
        city: "Ho Chi Minh City",
        tier_level: "VIP",
        created_at: "2025-02-03",
      },
      {
        cust_id: 3,
        full_name: "Le Quang Huy",
        email: "lequanghuy@example.com",
        city: "Ho Chi Minh City",
        tier_level: "VIP",
        created_at: "2025-02-18",
      },
    ],
  },
  {
    tableName: "products",
    ddl: `CREATE TABLE products (
  prod_id INTEGER PRIMARY KEY,
  prod_name TEXT NOT NULL,
  category TEXT NOT NULL,
  unit_price REAL NOT NULL CHECK (unit_price >= 0),
  stock_qty INTEGER NOT NULL CHECK (stock_qty >= 0)
);`,
    columns: [
      { name: "prod_id", type: "INTEGER", notnull: true, pk: true },
      { name: "prod_name", type: "TEXT", notnull: true, pk: false },
      { name: "category", type: "TEXT", notnull: true, pk: false },
      { name: "unit_price", type: "REAL", notnull: true, pk: false },
      { name: "stock_qty", type: "INTEGER", notnull: true, pk: false },
    ],
    sampleRows: [
      {
        prod_id: 1,
        prod_name: "MacBook Pro 14 M4",
        category: "Laptops",
        unit_price: 1899,
        stock_qty: 14,
      },
      {
        prod_id: 2,
        prod_name: "Dell UltraSharp 27 4K",
        category: "Monitors",
        unit_price: 649,
        stock_qty: 22,
      },
      {
        prod_id: 3,
        prod_name: "Keychron Q1 Pro Mechanical Keyboard",
        category: "Accessories",
        unit_price: 199,
        stock_qty: 45,
      },
    ],
  },
  {
    tableName: "orders",
    ddl: `CREATE TABLE orders (
  ord_id INTEGER PRIMARY KEY,
  cust_id INTEGER NOT NULL REFERENCES customers(cust_id) ON DELETE CASCADE,
  ord_date TEXT NOT NULL,
  ord_st_cd TEXT NOT NULL CHECK (ord_st_cd IN ('PENDING', 'SHIPPED', 'DELIVERED', 'CANCELLED')),
  total_amt REAL NOT NULL CHECK (total_amt >= 0)
);`,
    columns: [
      { name: "ord_id", type: "INTEGER", notnull: true, pk: true },
      { name: "cust_id", type: "INTEGER", notnull: true, pk: false, fkTarget: "customers.cust_id" },
      { name: "ord_date", type: "TEXT", notnull: true, pk: false },
      {
        name: "ord_st_cd",
        type: "TEXT",
        notnull: true,
        pk: false,
        note: "PENDING | SHIPPED | DELIVERED | CANCELLED",
      },
      { name: "total_amt", type: "REAL", notnull: true, pk: false },
    ],
    sampleRows: [
      {
        ord_id: 101,
        cust_id: 1,
        ord_date: "2026-10-02",
        ord_st_cd: "DELIVERED",
        total_amt: 1998,
      },
      {
        ord_id: 102,
        cust_id: 1,
        ord_date: "2026-11-18",
        ord_st_cd: "PENDING",
        total_amt: 328,
      },
      {
        ord_id: 103,
        cust_id: 2,
        ord_date: "2026-10-05",
        ord_st_cd: "DELIVERED",
        total_amt: 5891,
      },
    ],
  },
  {
    tableName: "order_items",
    ddl: `CREATE TABLE order_items (
  item_id INTEGER PRIMARY KEY,
  ord_id INTEGER NOT NULL REFERENCES orders(ord_id) ON DELETE CASCADE,
  prod_id INTEGER NOT NULL REFERENCES products(prod_id),
  quantity INTEGER NOT NULL CHECK (quantity > 0),
  subtotal REAL NOT NULL CHECK (subtotal >= 0)
);`,
    columns: [
      { name: "item_id", type: "INTEGER", notnull: true, pk: true },
      { name: "ord_id", type: "INTEGER", notnull: true, pk: false, fkTarget: "orders.ord_id" },
      { name: "prod_id", type: "INTEGER", notnull: true, pk: false, fkTarget: "products.prod_id" },
      { name: "quantity", type: "INTEGER", notnull: true, pk: false },
      { name: "subtotal", type: "REAL", notnull: true, pk: false },
    ],
    sampleRows: [
      { item_id: 1, ord_id: 101, prod_id: 1, quantity: 1, subtotal: 1899 },
      { item_id: 2, ord_id: 101, prod_id: 4, quantity: 1, subtotal: 99 },
      { item_id: 3, ord_id: 102, prod_id: 3, quantity: 1, subtotal: 199 },
    ],
  },
];
