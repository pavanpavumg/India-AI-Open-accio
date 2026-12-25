import React from "react";
import {
  AlertTriangle,
  CheckCircle2,
  Clock,
  Flame,
  Package,
  RefreshCw,
  ShieldAlert,
  ShieldCheck,
  ShoppingBag,
  Trash2,
  Truck,
  XCircle,
} from "lucide-react";
import { CartState, Order } from "../types";

interface CartPanelProps {
  cart: CartState | null;
  orders: Order[];
  onRemoveItem: (dishId: string) => Promise<void>;
  onClearCart: () => Promise<void>;
  onCheckout: () => Promise<void>;
  onCancelOrder: (orderId: string) => Promise<void>;
  onAdvanceSimulator: () => Promise<void>;
}

const ORDER_STEPS = ["PLACED", "ACCEPTED", "PREPARING", "OUT_FOR_DELIVERY", "DELIVERED"];

const SafetyBadge: React.FC<{ badge: "SAFE" | "WARNING" | "BLOCKED" }> = ({ badge }) => {
  if (badge === "BLOCKED") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-bold text-rose-700 border border-rose-200">
        <ShieldAlert className="h-3.5 w-3.5" />
        BLOCKED
      </span>
    );
  }
  if (badge === "WARNING") {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-amber-100 px-2.5 py-1 text-xs font-bold text-amber-800 border border-amber-200">
        <AlertTriangle className="h-3.5 w-3.5" />
        WARNING
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-bold text-emerald-700 border border-emerald-200">
      <ShieldCheck className="h-3.5 w-3.5" />
      SAFE
    </span>
  );
};

export const CartPanel: React.FC<CartPanelProps> = ({
  cart,
  orders,
  onRemoveItem,
  onClearCart,
  onCheckout,
  onCancelOrder,
  onAdvanceSimulator,
}) => {
  const subtotal = cart?.subtotal ?? 0;
  const budgetLimit = cart?.budget ?? 500;
  const budgetPct = Math.min(100, Math.round((subtotal / Math.max(1, budgetLimit)) * 100));
  const badge = cart?.safety?.badge ?? "SAFE";

  return (
    <aside className="flex h-[calc(100vh-120px)] min-h-[540px] flex-col gap-4 overflow-y-auto">
      <div className="rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <ShoppingBag className="h-4 w-4 text-orange-600" />
            <h2 className="text-sm font-bold text-slate-900">
              Live Cart {cart?.item_count ? `(${cart.item_count})` : ""}
            </h2>
          </div>
          <SafetyBadge badge={badge} />
        </div>

        {cart && cart.items.length > 0 ? (
          <div className="mt-3 space-y-3">
            <div className="flex items-center justify-between text-xs text-slate-500">
              <span className="font-semibold text-slate-700">{cart.restaurant_name}</span>
              <span className="inline-flex items-center gap-1">
                <Clock className="h-3.5 w-3.5" />
                {cart.eta_minutes} mins ETA
              </span>
            </div>

            <div className="divide-y divide-slate-100">
              {cart.items.map((item) => (
                <div key={item.id} className="flex items-start justify-between gap-2 py-2">
                  <div>
                    <div className="text-xs font-semibold text-slate-800">
                      {item.quantity}x {item.dish_name}
                    </div>
                    <div className="mt-0.5 flex flex-wrap items-center gap-1.5 text-[11px] text-slate-500">
                      <span className="uppercase font-medium text-emerald-700">
                        {item.veg_type}
                        {item.jain_friendly ? " • Jain" : ""}
                      </span>
                      <span>•</span>
                      <span className="inline-flex items-center gap-0.5">
                        <Flame className="h-3 w-3 text-orange-500" />
                        {item.spice_level}/5
                      </span>
                      <span>•</span>
                      <span>
                        Allergens: {item.allergens.length ? item.allergens.join(", ") : "none"}
                      </span>
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className="text-xs font-semibold text-slate-800">
                      ₹{item.line_total}
                    </span>
                    <button
                      type="button"
                      onClick={() => onRemoveItem(item.dish_id)}
                      className="rounded p-1 text-slate-400 hover:bg-rose-50 hover:text-rose-600"
                      title="Remove item"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              ))}
            </div>

            {cart.safety.violations.length > 0 && (
              <div className="rounded-lg bg-rose-50 p-2.5 text-xs text-rose-800 border border-rose-200">
                {cart.safety.violations.map((v, idx) => (
                  <div key={idx}>{v}</div>
                ))}
              </div>
            )}
            {cart.safety.warnings.length > 0 && (
              <div className="rounded-lg bg-amber-50 p-2.5 text-xs text-amber-800 border border-amber-200">
                {cart.safety.warnings.map((w, idx) => (
                  <div key={idx}>{w}</div>
                ))}
              </div>
            )}

            <div>
              <div className="flex justify-between text-xs mb-1">
                <span className="font-medium text-slate-600">Subtotal vs Budget</span>
                <span className="font-bold text-slate-900">
                  ₹{subtotal} / ₹{budgetLimit}
                </span>
              </div>
              <div className="h-2 w-full overflow-hidden rounded-full bg-slate-100">
                <div
                  className={`h-full transition-all ${
                    subtotal > budgetLimit ? "bg-amber-500" : "bg-emerald-500"
                  }`}
                  style={{ width: `${budgetPct}%` }}
                />
              </div>
            </div>

            <div className="flex items-center gap-2 pt-1">
              <button
                type="button"
                disabled={!cart.safety.safe}
                onClick={onCheckout}
                className="flex-1 rounded-xl bg-orange-600 px-3 py-2 text-xs font-semibold text-white hover:bg-orange-700 disabled:opacity-50 transition"
              >
                Place Order (₹{subtotal})
              </button>
              <button
                type="button"
                onClick={onClearCart}
                className="rounded-xl border border-slate-200 px-3 py-2 text-xs font-semibold text-slate-600 hover:bg-slate-50"
              >
                Clear
              </button>
            </div>
          </div>
        ) : (
          <div className="py-8 text-center text-xs text-slate-400">
            Your cart is empty. Ask Twiggy Genie to discover and add safe dishes.
          </div>
        )}
      </div>

      <div className="flex-1 rounded-2xl border border-slate-200 bg-white p-4 shadow-sm">
        <div className="flex items-center justify-between border-b border-slate-100 pb-3">
          <div className="flex items-center gap-2">
            <Truck className="h-4 w-4 text-orange-600" />
            <h2 className="text-sm font-bold text-slate-900">Order Tracker</h2>
          </div>
          <button
            type="button"
            onClick={onAdvanceSimulator}
            className="inline-flex items-center gap-1 rounded-lg border border-slate-200 px-2 py-1 text-[11px] font-medium text-slate-600 hover:bg-slate-50"
          >
            <RefreshCw className="h-3 w-3" />
            Tick State
          </button>
        </div>

        {orders.length === 0 ? (
          <div className="py-8 text-center text-xs text-slate-400">
            No active or past orders yet.
          </div>
        ) : (
          <div className="mt-3 space-y-3">
            {orders.slice(0, 4).map((order) => {
              const stepIdx = ORDER_STEPS.indexOf(order.status);
              const isCancelled = order.status === "CANCELLED";
              const canCancel = ["PLACED", "ACCEPTED", "PREPARING"].includes(order.status);

              return (
                <div
                  key={order.id}
                  className="rounded-xl border border-slate-200 bg-slate-50/60 p-3 text-xs"
                >
                  <div className="flex items-center justify-between gap-2">
                    <div>
                      <span className="font-bold text-slate-900">{order.id}</span>
                      <span className="ml-2 text-slate-600">{order.restaurant_name}</span>
                    </div>
                    <span
                      className={`rounded-full px-2 py-0.5 text-[10px] font-bold ${
                        isCancelled
                          ? "bg-rose-100 text-rose-700"
                          : order.status === "DELIVERED"
                          ? "bg-emerald-100 text-emerald-700"
                          : "bg-sky-100 text-sky-700"
                      }`}
                    >
                      {order.status.replaceAll("_", " ")}
                    </span>
                  </div>

                  <div className="mt-1 flex items-center justify-between text-[11px] text-slate-500">
                    <span>
                      {order.items.map((i) => `${i.quantity}x ${i.dish_name}`).join(", ")}
                    </span>
                    <span className="font-semibold text-slate-800">₹{order.total_amount}</span>
                  </div>

                  {!isCancelled && (
                    <div className="mt-2.5 flex items-center gap-1">
                      {ORDER_STEPS.map((st, i) => {
                        const active = stepIdx >= i;
                        return (
                          <div key={st} className="flex-1">
                            <div
                              className={`h-1.5 rounded-full transition-all ${
                                active ? "bg-emerald-500" : "bg-slate-200"
                              }`}
                            />
                            <div className="mt-1 text-[9px] text-center font-medium text-slate-500 truncate">
                              {st.split("_")[0]}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  )}

                  <div className="mt-2 flex items-center justify-between text-[11px] text-slate-500">
                    <span className="inline-flex items-center gap-1">
                      {order.status === "DELIVERED" ? (
                        <>
                          <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" /> Delivered
                        </>
                      ) : isCancelled ? (
                        <>
                          <XCircle className="h-3.5 w-3.5 text-rose-500" /> Cancelled
                        </>
                      ) : (
                        <>
                          <Package className="h-3.5 w-3.5 text-orange-500" />
                          ETA {order.eta_minutes}m
                          {order.delivery_partner ? ` • ${order.delivery_partner}` : ""}
                        </>
                      )}
                    </span>

                    {canCancel && (
                      <button
                        type="button"
                        onClick={() => onCancelOrder(order.id)}
                        className="font-semibold text-rose-600 hover:underline"
                      >
                        Cancel
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </div>
    </aside>
  );
};
