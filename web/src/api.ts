// The JSON API (sonasetu/app.py). Same origin, session cookie. Amounts go up as the text the jeweller typed.

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

async function call<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { credentials: "same-origin", ...init });
  } catch {
    throw new ApiError(0, "No connection. Check the internet and try again.");
  }
  const data = response.headers.get("content-type")?.includes("json") ? await response.json() : null;
  if (!response.ok) throw new ApiError(response.status, data?.error ?? "Something went wrong. Try again.");
  return data as T;
}

export const get = <T>(path: string) => call<T>(path);

export function post<T = { ok: boolean }>(path: string, body: object | FormData = {}): Promise<T> {
  if (body instanceof FormData) return call<T>(path, { method: "POST", body });
  return call<T>(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
}

// --- shapes the server returns -------------------------------------------------------------------

export interface Me {
  id: number;
  name: string;
  phone: string;
  upi_vpa: string | null;
  gstin: string | null;
  address: string | null;
  today: string;
  states: Record<string, string>;
}

export interface Owed {
  cash: number;
  gold: number;
  cash_paid: number;
  gold_paid: number;
  karigar_pays: boolean;
  karigar_gives_gold: boolean;
}

export interface OrderRow {
  id: number;
  relationship_id: number;
  karigar_id: number;
  karigar: string;
  title: string;
  work_type: string;
  target_touch_bp: number;
  wastage_bp: number;
  basis: string;
  labour_basis: string;
  labour_paise: number;
  due_date: string;
  occasion_date: string | null;
  created_at: string;
  status: string;
  out_mg: number;
  unanswered: number;
  disputed: number;
  days_to_due: number;
  days_out: number;
  overdue: boolean;
  silent: boolean;
  near_job_work_limit: boolean;
  due_after_occasion: boolean;
  attention: boolean;
  left: Owed | null;
}

export interface KarigarRow {
  id: number;
  karigar_id: number;
  name: string;
  phone: string;
  lang: string;
  party_type: string;
  upi_vpa: string | null;
  cap_fine_mg: number | null;
  gstin: string | null;
  address: string | null;
  state_code: string | null;
  held: number;
  open_orders: number;
  late: number;
  silent: boolean;
  last_heard: string | null;
  demo: boolean;
}

export interface Home {
  today: string;
  orders: OrderRow[];
  karigars: KarigarRow[];
  gold_out_mg: number;
  late: number;
  late_mg: number;
  you_owe_paise: number;
  owed_to_you_paise: number;
}

export interface Entry {
  id: number;
  job_id: number;
  kind: "issue" | "receipt" | "scrap";
  gross_mg: number;
  stone_mg: number;
  touch_bp: number;
  touch_method: string;
  fine_mg: number;
  pieces: number;
  note: string | null;
  created_at: string;
  ack: "confirm" | "dispute" | null;
  ack_note: string | null;
  ack_via: "whatsapp" | "sim" | null;
  ack_at: string | null;
  void_reason: string | null;
  void_at: string | null;
  challan: string | null;
  photo: number; // 1 if a photo of the scale was taken with this lot
}

export interface Settlement {
  id: number;
  issued_mg: number;
  finished_mg: number;
  scrap_mg: number;
  allowance_mg: number;
  earned_mg: number;
  shortfall_mg: number;
  labour_paise: number;
  bhav_paise_per_g: number | null;
  net_paise: number;
  created_at: string;
  ack: "confirm" | "dispute" | null;
  ack_note: string | null;
  ack_via: string | null;
  ack_at: string | null;
}

export interface Payment {
  id: number;
  mode: "upi" | "cash" | "gold";
  amount: number;
  ref: string | null;
  created_at: string;
  ack: "confirm" | "dispute" | null;
  ack_note: string | null;
  ack_via: string | null;
  void_reason: string | null;
  void_at: string | null;
}

export interface Reconciliation {
  issued: number;
  finished: number;
  scrap: number;
  allowance: number;
  out: number;
  earned: number;
  shortfall: number;
}

export interface OrderDetail {
  today: string;
  status: string;
  job: Omit<OrderRow, "status" | "out_mg" | "karigar" | "left" | "days_to_due" | "days_out" | "overdue" | "silent" |
    "near_job_work_limit" | "due_after_occasion" | "attention" | "unanswered" | "disputed" | "karigar_id">;
  karigar: KarigarRow & { opted_out_at: string | null };
  demo: boolean;
  entries: Entry[];
  rec: Reconciliation;
  settlement: Settlement | null;
  payments: Payment[];
  left: Owed | null;
  upi: { link: string; qr: string } | null;
  due_changes: { due_date: string; reason: string; created_at: string }[];
  delivery: Record<string, { status: string; error: string | null }>;
  said: Record<string, { id: number; text: string; audio: boolean }[]>;
}

export interface KarigarDetail {
  today: string;
  karigar: KarigarRow & { opted_out_at: string | null };
  orders: (OrderDetail["job"] & { status: string; out_mg: number; overdue: boolean })[];
  record: { orders: number; done: number; late: number; confirmed: number; disputed: number; waiting: number };
}

export interface ChallanRow {
  id: number;
  number: string;
  created_at: string;
  gross_mg: number;
  fine_mg: number;
  void_at: string | null;
  job_id: number;
  title: string;
  karigar: string;
}

export interface Challan {
  number: string;
  entry: Entry & { title: string; work_type: string; due_date: string };
  rel: KarigarRow;
  shop: { name: string; phone: string; gstin: string | null; address: string | null };
  hsn: [string, string];
  inter_state: boolean;
  state: string;
  return_by: string;
  value: number | null;
}

export interface PhoneView {
  karigar: { id: number; name: string; lang: string; phone: string; latest_order: number | null };
  feed: {
    at: string;
    who: "jeweller" | "karigar" | "bot";
    text: string;
    subject?: string;
    id?: number;
    open?: boolean;
    voided?: string | null;
    audio?: number | null;
    photo?: boolean;
  }[];
  buttons: { confirm: string; dispute: string };
  demo: boolean;
  whatsapp_on: boolean;
  voice_on: boolean;
  assistant: string;
  balance: string[];
}
