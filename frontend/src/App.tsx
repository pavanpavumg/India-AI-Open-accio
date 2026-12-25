import React, { useCallback, useEffect, useState } from "react";
import { CartPanel } from "./components/CartPanel";
import { ChatPanel } from "./components/ChatPanel";
import { ProfileBar } from "./components/ProfileBar";
import { CartState, Order, UserProfile } from "./types";

const DEFAULT_PROFILE: UserProfile = {
  id: 1,
  email: "aarav@twiggy.local",
  name: "Aarav Sharma",
  address: "100 Feet Road, Indiranagar, Bengaluru",
  city: "Bengaluru",
  diet: "veg",
  allergens: ["peanut"],
  budget: 500,
  max_eta_minutes: 40,
};

export function App() {
  const [profiles, setProfiles] = useState<UserProfile[]>([DEFAULT_PROFILE]);
  const [activeProfile, setActiveProfile] = useState<UserProfile>(DEFAULT_PROFILE);
  const [authToken, setAuthToken] = useState<string>("");
  const [cart, setCart] = useState<CartState | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);

  const authHeaders = useCallback(
    (profileId: number, token: string): Record<string, string> => ({
      ...(token ? { Authorization: `Bearer ${token}` } : {}),
      "X-User-Id": String(profileId),
    }),
    []
  );

  const fetchCartAndOrders = useCallback(
    async (profileId: number, token: string) => {
      const headers = authHeaders(profileId, token);
      const [cartResp, ordersResp] = await Promise.all([
        fetch("/api/cart", { headers }),
        fetch("/api/orders", { headers }),
      ]);
      if (cartResp.ok) setCart(await cartResp.json());
      if (ordersResp.ok) setOrders(await ordersResp.json());
    },
    [authHeaders]
  );

  const authenticatePersona = useCallback(
    async (profile: UserProfile) => {
      const resp = await fetch("/api/eval/token", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          email: profile.email,
          city: profile.city,
          diet: profile.diet,
          allergens: profile.allergens,
          budget: profile.budget,
        }),
      });
      if (resp.ok) {
        const data = await resp.json();
        setAuthToken(data.token);
        setActiveProfile(data.user);
        await fetchCartAndOrders(data.user.id, data.token);
      }
    },
    [fetchCartAndOrders]
  );

  const handleAuthSuccess = async (token: string, user: UserProfile) => {
    setAuthToken(token);
    setActiveProfile(user);
    setProfiles((prev) =>
      prev.some((p) => p.id === user.id) ? prev : [...prev, user]
    );
    await fetchCartAndOrders(user.id, token);
  };

  useEffect(() => {
    (async () => {
      const resp = await fetch("/api/profiles");
      if (resp.ok) {
        const list: UserProfile[] = await resp.json();
        if (list.length > 0) {
          setProfiles(list);
          await authenticatePersona(list[0]);
        }
      }
    })();
  }, [authenticatePersona]);

  useEffect(() => {
    const timer = setInterval(() => {
      fetchCartAndOrders(activeProfile.id, authToken).catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, [activeProfile.id, authToken, fetchCartAndOrders]);

  const handleUpdateProfile = async (updates: Partial<UserProfile>) => {
    const resp = await fetch("/api/profile", {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(activeProfile.id, authToken),
      },
      body: JSON.stringify(updates),
    });
    if (resp.ok) {
      const updated: UserProfile = await resp.json();
      setActiveProfile(updated);
      setProfiles((prev) => prev.map((p) => (p.id === updated.id ? updated : p)));
      await fetchCartAndOrders(updated.id, authToken);
    }
  };

  const handleRemoveItem = async (dishId: string) => {
    const resp = await fetch(`/api/cart/items/${dishId}`, {
      method: "DELETE",
      headers: authHeaders(activeProfile.id, authToken),
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.cart) setCart(data.cart);
    }
  };

  const handleClearCart = async () => {
    const resp = await fetch("/api/cart", {
      method: "DELETE",
      headers: authHeaders(activeProfile.id, authToken),
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.cart) setCart(data.cart);
    }
  };

  const handleCheckout = async () => {
    const resp = await fetch("/api/orders/checkout", {
      method: "POST",
      headers: authHeaders(activeProfile.id, authToken),
    });
    if (resp.ok) {
      await fetchCartAndOrders(activeProfile.id, authToken);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    const resp = await fetch(`/api/orders/${orderId}/cancel`, {
      method: "POST",
      headers: authHeaders(activeProfile.id, authToken),
    });
    if (resp.ok) {
      await fetchCartAndOrders(activeProfile.id, authToken);
    }
  };

  const handleAdvanceSimulator = async () => {
    await fetch("/api/orders/simulate-tick", { method: "POST" });
    await fetchCartAndOrders(activeProfile.id, authToken);
  };

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <ProfileBar
        profiles={profiles}
        activeProfile={activeProfile}
        onSelectProfile={authenticatePersona}
        onUpdateProfile={handleUpdateProfile}
        onAuthSuccess={handleAuthSuccess}
      />

      <main className="mx-auto grid max-w-7xl grid-cols-1 gap-4 p-4 lg:grid-cols-12">
        <div className="lg:col-span-7 xl:col-span-8">
          <ChatPanel
            profile={activeProfile}
            authToken={authToken}
            onCartUpdated={setCart}
            onOrderUpdated={(order) =>
              setOrders((prev) => [order, ...prev.filter((o) => o.id !== order.id)])
            }
            onRefreshAll={() => fetchCartAndOrders(activeProfile.id, authToken)}
          />
        </div>

        <div className="lg:col-span-5 xl:col-span-4">
          <CartPanel
            cart={cart}
            orders={orders}
            onRemoveItem={handleRemoveItem}
            onClearCart={handleClearCart}
            onCheckout={handleCheckout}
            onCancelOrder={handleCancelOrder}
            onAdvanceSimulator={handleAdvanceSimulator}
          />
        </div>
      </main>
    </div>
  );
}

export default App;
