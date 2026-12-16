import type { ContextManifest } from "./profiler";

export interface SampleScenario {
  id: string;
  label: string;
  description: string;
  csv: string;
  manifest: ContextManifest;
}

export const SAMPLE_SCENARIOS: SampleScenario[] = [
  {
    id: "dirty-enterprise",
    label: "Dirty Enterprise Revenue (NOT_READY)",
    description:
      "Simulates mixed date formats, cryptic column c_seg_01, unmasked customer PII, duplicate rows, and conflicting Sales vs Finance ARR definitions.",
    csv: `order_id,c_seg_01,order_date,gross_amount,customer_email,region
ORD-1001,ENT,2026-01-15,"$12,500.00",alice@acme.io,NA
ORD-1002,SMB,01/22/2026,4800.50,bob@northstar.co,EMEA
ORD-1002,SMB,01/22/2026,4800.50,bob@northstar.co,EMEA
ORD-1004,N/A,2026-02-03,TBD,carol@globex.com,
ORD-1005,ENT,2026-02-11,9300.00,dave@initech.org,APAC`,
    manifest: {
      dataset_name: "enterprise_revenue_raw",
      owner: "",
      columns: {
        order_id: { description: "Unique sales order identifier" },
        order_date: { description: "Order booking date" },
      },
      metrics: [
        {
          name: "ARR",
          aliases: ["annual_recurring_revenue"],
          formula: "SUM(gross_amount) * 12",
          source_columns: ["gross_amount"],
          grain: "monthly",
          unit: "USD",
          owner: "RevOps",
          domain: "sales",
          filters: "c_seg_01 = 'ENT'",
        },
        {
          name: "annual_recurring_revenue",
          formula: "SUM(net_amount) * 12",
          source_columns: ["net_amount"],
          grain: "quarterly",
          unit: "USD",
          owner: "",
          domain: "finance",
          filters: "status = 'closed_won'",
        },
      ],
    },
  },
  {
    id: "governed-orders",
    label: "Governed Clean Orders (READY)",
    description:
      "Well-typed, deduplicated dataset with full column descriptions, canonical metric contracts, and zero PII exposure.",
    csv: `order_id,customer_segment,order_date,net_revenue_usd,region_code
ORD-9001,Enterprise,2026-03-01,14200.00,US-EAST
ORD-9002,MidMarket,2026-03-02,6400.00,EU-WEST
ORD-9003,Enterprise,2026-03-03,21850.50,APAC-SG
ORD-9004,MidMarket,2026-03-04,5120.00,US-WEST`,
    manifest: {
      dataset_name: "governed_orders_gold",
      owner: "data-platform@company.internal",
      columns: {
        order_id: { description: "Primary order identifier" },
        customer_segment: { description: "Standardized B2B account tier" },
        order_date: { description: "ISO-8601 booking date in UTC" },
        net_revenue_usd: { description: "Net recognized revenue in USD" },
        region_code: { description: "Canonical ISO regional territory code" },
      },
      metrics: [
        {
          name: "net_revenue",
          formula: "SUM(net_revenue_usd)",
          source_columns: ["net_revenue_usd"],
          grain: "daily",
          unit: "USD",
          owner: "finance-analytics@company.internal",
          domain: "finance",
          filters: "net_revenue_usd > 0",
        },
      ],
    },
  },
];
