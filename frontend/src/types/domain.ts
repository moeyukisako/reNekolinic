export type User = {
  id: string;
  username: string;
  real_name: string;
  role: string;
  is_active: boolean;
  permissions: string[];
};

export type Payment = {
  id: string;
  order_no: string;
  prescription_id: string;
  amount: number;
  channel: string;
  platform_order_no?: string | null;
  status: string;
  paid_at?: string | null;
  created_at?: string;
  operator_id: string;
  operator_name?: string | null;
};

export type Drug = {
  id: string;
  generic_name: string;
  product_name?: string | null;
  specification: string;
  retail_price: number;
  is_active: boolean;
};

export type InventoryBatch = {
  id: string;
  drug_id: string;
  batch_number: string;
  expire_date: string;
  available_quantity_min: number;
  reserved_quantity_min: number;
  sellable_quantity_min: number;
};

export type WorkflowTask = {
  id: string;
  event_id: string;
  task_type: string;
  aggregate_type: string;
  aggregate_id: string;
  status: 'OPEN' | 'CLAIMED' | 'RESOLVED' | 'CANCELLED' | 'EXPIRED';
  priority: number;
  audience_role: string;
  assignee_id?: string | null;
  assignee_name?: string | null;
  due_at?: string | null;
  claimed_at?: string | null;
  resolved_at?: string | null;
  created_at: string;
  updated_at: string;
  resolution_note?: string | null;
  context: { prescription_id?: string; prescription_no?: string; order_no?: string; refund_no?: string; original_payment_id?: string; return_no?: string; receipt_no?: string; patient_name?: string };
};
