// Canonical sample statement in the server ingest schema (source_id, target_id, ...).
// The investigation page uploads these exact bytes, so the header must match the
// batch ingest contract; older bank-style headers were rejected with HTTP 400.
export const SAMPLE_SBI_CSV = `source_id,target_id,amount,asset,timestamp,utr,bank_name
SBI_ACC_001,WAZIRX_ESCROW_01,470000,INR,2026-09-08T10:31:04+05:30,420192830192,State Bank of India
SBI_ACC_001,HDFC_MULE_01,120000,INR,2026-09-08T10:31:40+05:30,420192830193,State Bank of India
SBI_ACC_001,HDFC_MULE_02,80000,INR,2026-09-08T10:32:10+05:30,420192830194,HDFC Bank
SBI_ACC_001,HDFC_MULE_03,45000,INR,2026-09-08T10:32:44+05:30,420192830195,HDFC Bank
SBI_ACC_001,ICICI_MULE_01,15000,INR,2026-09-08T10:33:02+05:30,420192830196,ICICI Bank
`

// Amount in INR sent by the dashboard sample webhook. The button label and the
// toast both read this value, so the screen never names a different amount.
export const SAMPLE_HOP_AMOUNT = 10000
