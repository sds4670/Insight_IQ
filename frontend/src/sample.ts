import type { Dataset } from "./types";

// Offline first-run sample so the Confirm screen renders without an upload.
export const SAMPLE_DATASET: Dataset = {
  id: 0,
  name: "sample.csv",
  row_count: 541909,
  confirmed: false,
  columns: [
    { id: 1, name: "InvoiceNo", ordinal: 0, sql_type: "VARCHAR", raw_type: "VARCHAR",
      missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null,
      suggested_unit: "none", suggested_currency: null,
      is_date_like: false, detected_date_format: null, date_format: null, confirmed: false },
    { id: 2, name: "Quantity", ordinal: 1, sql_type: "BIGINT", raw_type: "VARCHAR",
      missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null,
      suggested_unit: "count", suggested_currency: null,
      is_date_like: false, detected_date_format: null, date_format: null, confirmed: false },
    { id: 3, name: "InvoiceDate", ordinal: 2, sql_type: "VARCHAR", raw_type: "VARCHAR",
      missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null,
      suggested_unit: "none", suggested_currency: null,
      is_date_like: true, detected_date_format: "iso_datetime", date_format: null, confirmed: false },
    { id: 4, name: "UnitPrice", ordinal: 3, sql_type: "DOUBLE", raw_type: "VARCHAR",
      missing_count: 0, failed_count: 0, description: "", unit: "none", currency: null,
      suggested_unit: "money", suggested_currency: "GBP",
      is_date_like: false, detected_date_format: null, date_format: null, confirmed: false },
    { id: 5, name: "CustomerID", ordinal: 4, sql_type: "DOUBLE", raw_type: "VARCHAR",
      missing_count: 135080, failed_count: 0, description: "", unit: "none", currency: null,
      suggested_unit: "none", suggested_currency: null,
      is_date_like: false, detected_date_format: null, date_format: null, confirmed: false },
  ],
};
