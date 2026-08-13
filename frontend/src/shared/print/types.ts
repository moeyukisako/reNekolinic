import type { PaperName } from './paper';

export type DocumentKind = 'PRESCRIPTION' | 'RETAIL_RECEIPT' | 'MEDICAL_RECORD';

export type ClinicProfile = {
  clinic_name: string;
  license_no: string;
  address: string;
  phone: string;
  logo_path?: string | null;
  /** Institution-wide, deliberately independent of the operator's UI language. */
  document_language: string;
  receipt_footer_note: string;
};

export type PrintRecord = {
  id: string;
  document_kind: DocumentKind;
  document_id: string;
  copy_no: number;
  paper: string;
  operator_id: string;
  created_at: string;
  operator_name?: string | null;
};

export type PrintRecordSummary = {
  document_kind: DocumentKind;
  document_id: string;
  copy_count: number;
  last_printed_at?: string | null;
};

export type PrescriptionPrintItem = {
  id: string;
  snapshot_name: string;
  snapshot_specification: string;
  snapshot_unit_price: number | string;
  quantity_min_unit: number;
  dose_per_admin?: number | null;
  role?: string | null;
  usage?: string | null;
  /** Catalogue facts read live from the drug, for "generic (brand)" and dosage form. */
  generic_name?: string | null;
  product_name?: string | null;
  dosage_form?: string | null;
  min_unit?: string | null;
  dispensing_category?: string | null;
};

export type PrescriptionPrintGroup = {
  id: string;
  group_no: number;
  group_type: string;
  route?: string | null;
  frequency?: string | null;
  days: number;
  drip_rate?: number | null;
  group_note?: string | null;
  items: PrescriptionPrintItem[];
};

/** How much of an order has been refunded, derived from the refund ledger. */
export type RefundState = 'NONE' | 'PARTIALLY_REFUNDED' | 'FULLY_REFUNDED';

/** Shared by prescriptions and retail receipts: both are `PrescriptionDetailResponse`. */
export type PrescriptionPrintData = {
  id: string;
  prescription_no: string;
  patient_name?: string | null;
  doctor_name?: string | null;
  status: string;
  order_type: string;
  total_amount: number | string;
  usage_summary?: string | null;
  created_at: string;
  items: PrescriptionPrintItem[];
  groups: PrescriptionPrintGroup[];
  /** Diagnoses from the linked medical record, primary first. */
  diagnoses?: { icd_code: string; disease_name: string; is_primary?: boolean }[];
  payment_channel?: string | null;
  paid_at?: string | null;
  refunded_amount?: number | string | null;
  refund_state?: RefundState;
  dispensed_by_name?: string | null;
};

export type MedicalRecordPrintData = {
  id: string;
  chief_complaint?: string | null;
  diagnosis?: string | null;
  diagnoses?: { icd_code: string; disease_name: string; description?: string | null }[];
  height_cm?: number | string | null;
  weight_kg?: number | string | null;
  temperature_c?: number | string | null;
  pulse?: number | null;
  systolic_bp?: number | null;
  diastolic_bp?: number | null;
  current_history?: string | null;
  past_history?: string | null;
  medical_advice?: string | null;
  allergy_history?: string | null;
  created_at: string;
  author_name?: string | null;
  addenda?: { id: string; content: string; author_name?: string | null; created_at: string }[];
};

export type PatientPrintData = {
  id: string;
  name: string;
  gender: string;
  phone?: string | null;
  id_card?: string | null;
  /** Authoritative printable age; `birth_date` is optional and may be absent. */
  age?: number | null;
  birth_date?: string | null;
  metadata?: Record<string, unknown>;
};

/** A document ready to render. `paper` is fixed per kind but overridable.
 *
 * A prescription's `patient` is optional: the detail payload already carries
 * `patient_name`, and gender and age are only printable where the caller has the
 * patient record to hand. Missing fields print blank rather than blocking.
 */
export type PrintJob =
  | { kind: 'PRESCRIPTION'; paper: PaperName; data: PrescriptionPrintData; patient?: PatientPrintData }
  | { kind: 'RETAIL_RECEIPT'; paper: PaperName; data: PrescriptionPrintData }
  | { kind: 'MEDICAL_RECORD'; paper: PaperName; data: MedicalRecordPrintData; patient: PatientPrintData };

export type PrescriptionPrintJob = Extract<PrintJob, { kind: 'PRESCRIPTION' }>;
export type RetailReceiptPrintJob = Extract<PrintJob, { kind: 'RETAIL_RECEIPT' }>;
export type MedicalRecordPrintJob = Extract<PrintJob, { kind: 'MEDICAL_RECORD' }>;

export const DEFAULT_PAPER: Record<DocumentKind, PaperName> = {
  PRESCRIPTION: 'A5',
  RETAIL_RECEIPT: 'RECEIPT_80',
  MEDICAL_RECORD: 'A4',
};

export function documentIdOf(job: PrintJob): string {
  return job.data.id;
}
