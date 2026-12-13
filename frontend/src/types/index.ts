export type UserRole = 'USER' | 'ADMIN';

export interface User {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  email_verified?: boolean;
  created_at: string;
  updated_at: string;
}

export interface Vehicle {
  id: string;
  make: string;
  model: string;
  category: string;
  price: number;
  quantity: number;
  year: number;
  fuel_type: string;
  transmission: string;
  description?: string;
  image_url?: string;
  created_at: string;
  updated_at: string;
}

export interface Token {
  access_token: string;
  token_type: string;
}

// The 11 reservation stages, in workflow order (must match the backend enum).
export const PURCHASE_STATUSES = [
  'Reservation Submitted',
  'Dealer Reviewing',
  'Confirmed',
  'Documents Verification',
  'Finance Approval',
  'Payment Pending',
  'Payment Received',
  'Ready for Delivery',
  'Delivered',
  'Cancelled',
  'Rejected',
] as const;

export type PurchaseStatus = (typeof PURCHASE_STATUSES)[number];

export interface TimelineEntry {
  status: string;
  timestamp: string;
  note?: string | null;
  actor?: string | null;
}

export interface Purchase {
  id: string;
  user_id: string;
  vehicle_id: string | null;
  vehicle_name: string;
  manufacturer: string;
  model: string;
  variant: string | null;
  purchase_price: number;
  quantity: number;
  status: PurchaseStatus;
  purchase_date: string;
  created_at: string;
  updated_at: string;
  
  // New Fields
  customer_name: string;
  customer_email: string;
  reservation_number: string;
  invoice_number: string;
  phone: string;
  alternate_phone?: string;
  address_line: string;
  city: string;
  state: string;
  country: string;
  postal_code: string;
  govt_id_type: string;
  /** Masked by the API (e.g. "****1234"); full values need the audited admin endpoint. */
  govt_id_number: string | null;
  driving_license_number?: string | null;
  /** Masked by the API as YYYY-**-**. */
  date_of_birth: string | null;
  finance_required: boolean;
  trade_in_required: boolean;
  preferred_visit_date: string;
  preferred_visit_time: string;
  customer_notes?: string;
  dealer_notes?: string;
  expected_delivery_date?: string;
  timeline?: TimelineEntry[] | string;
  reservation_status?: string;
  can_cancel?: boolean;
}

export interface WishlistItem {
  id: string;
  user_id: string;
  vehicle_id: string;
  created_at: string;
}

export interface CallbackRequest {
  id: string;
  name: string;
  phone: string;
  preferred_time: string;
  message: string | null;
  vehicle_id: string | null;
  created_at: string;
}

export interface PurchaseIdentity {
  id: string;
  reservation_number: string | null;
  customer_name: string;
  govt_id_type: string | null;
  govt_id_number: string | null;
  driving_license_number: string | null;
  date_of_birth: string | null;
}

export interface Paged<T> {
  items: T[];
  total: number;
}
