// The jeweller-facing words for the server's codes. Kept with the app, which is the only place they are shown.

export const STATUS: Record<string, string> = {
  open: "With the karigar",
  settlement_sent: "Settlement sent",
  settlement_disputed: "Settlement disputed",
  to_pay: "Payment due",
  payment_sent: "Payment awaiting confirmation",
  payment_disputed: "Payment disputed",
  done: "Settled",
};

export const KIND: Record<string, string> = {
  issue: "Gold given",
  receipt: "Finished work back",
  scrap: "Scrap or unused gold back",
};

export const WORK: Record<string, string> = {
  plain: "Plain",
  studded: "Studded",
  antique: "Antique",
  repair: "Repair",
  polish: "Polish",
};

export const BASIS: Record<string, string> = {
  issued: "fine gold given",
  finished: "fine gold in the finished pieces",
};

export const LABOUR: Record<string, string> = {
  per_gram: "per gram",
  per_piece: "per piece",
  fixed: "for the whole order",
};

export const METHOD: Record<string, string> = {
  declared: "Declared, not tested",
  touchstone: "Touchstone",
  karat_meter: "Karat meter",
  xrf: "XRF machine",
  hallmark: "Hallmarking centre",
  refiner: "Refiner's report",
};

export const PARTY: Record<string, string> = { karigar: "Karigar", workshop: "Workshop" };
export const LANG: Record<string, string> = { hi: "Hindi", kn: "Kannada", en: "English" };
export const MODE: Record<string, string> = { upi: "UPI", cash: "Cash", gold: "Fine gold" };

export const DELIVERY: Record<string, string> = {
  sent: "sent",
  delivered: "delivered",
  read: "read",
  failed: "not delivered",
  held: "waiting for him to message first (WhatsApp's 24-hour rule)",
  retry: "will try again",
  pending: "sending",
  sending: "sending",
  not_sent: "demo, not sent",
};

/** Which group an order's status falls in on the orders screen. */
export function stage(status: string): "open" | "settling" | "done" {
  return status === "open" ? "open" : status === "done" ? "done" : "settling";
}
