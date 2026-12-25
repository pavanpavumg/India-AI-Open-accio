export interface UserProfile {
  id: number;
  email: string;
  name: string;
  address: string;
  city: string;
  lat?: number;
  lng?: number;
  diet: string;
  allergens: string[];
  budget: number;
  max_eta_minutes: number;
}

export interface SafetyEvaluation {
  safe: boolean;
  badge: "SAFE" | "WARNING" | "BLOCKED";
  violations: string[];
  warnings: string[];
  requires_confirmation?: boolean;
  requires_high_value_reconfirmation?: boolean;
  confirmation_reasons?: string[];
}

export interface CartItem {
  id: number;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[];
  restaurant_id: string;
  restaurant_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
  notes?: string | null;
  safety: SafetyEvaluation;
}

export interface CartState {
  user_id: number;
  restaurant_id: string | null;
  restaurant_name: string | null;
  eta_minutes: number | null;
  items: CartItem[];
  item_count: number;
  subtotal: number;
  budget: number;
  exceeds_high_value_threshold: boolean;
  safety: SafetyEvaluation;
}

export interface ConfirmationItem {
  id: string;
  user_id?: number;
  action: string;
  summary: string;
  requires_high_value_reconfirmation?: boolean;
  status?: string;
}

export interface ToolTrace {
  tool: string;
  args: Record<string, unknown>;
  result?: unknown;
  duration_ms?: number;
  status: "running" | "done";
}

export interface ChatMessage {
  id: string;
  role: "user" | "assistant";
  content: string;
  toolTraces?: ToolTrace[];
  safetyAlert?: {
    dish_name?: string;
    safety: SafetyEvaluation;
  } | null;
  confirmation?: ConfirmationItem | null;
  confirmationStatus?: "pending" | "approved" | "rejected";
  streaming?: boolean;
}

export interface OrderItemSnapshot {
  dish_id: string;
  dish_name: string;
  quantity: number;
  unit_price: number;
  line_total: number;
}

export interface OrderHistoryEntry {
  status: string;
  timestamp: string;
  note: string;
}

export interface Order {
  id: string;
  user_id: number;
  restaurant_id: string;
  restaurant_name: string;
  confirmation_id: string;
  items: OrderItemSnapshot[];
  total_amount: number;
  delivery_address: string;
  status: "PLACED" | "ACCEPTED" | "PREPARING" | "OUT_FOR_DELIVERY" | "DELIVERED" | "CANCELLED";
  eta_minutes: number;
  delivery_partner?: string | null;
  status_history: OrderHistoryEntry[];
  created_at: string;
  updated_at: string;
}
