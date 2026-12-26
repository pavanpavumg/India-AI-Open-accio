import React, { useCallback, useEffect, useState } from "react";
import { apiUrl } from "./api";
import { AuthScreen } from "./components/AuthScreen";
import { CartPanel } from "./components/CartPanel";
import { ChatPanel } from "./components/ChatPanel";
import { ProfileBar } from "./components/ProfileBar";
import { CartState, Order, UserProfile } from "./types";

const TOKEN_STORAGE_KEY = "twiggy_genie_token";

export function App() {
  const [authToken, setAuthToken] = useState<string>(
    () => localStorage.getItem(TOKEN_STORAGE_KEY) || ""
  );
  const [activeProfile, setActiveProfile] = useState<UserProfile | null>(null);
  const [checkingSession, setCheckingSession] = useState<boolean>(true);
  const [cart, setCart] = useState<CartState | null>(null);
  const [orders, setOrders] = useState<Order[]>([]);

  const authHeaders = useCallback(
    (token: string): Record<string, string> => ({
      Authorization: `Bearer ${token}`,
    }),
    []
  );

  const fetchCartAndOrders = useCallback(
    async (token: string) => {
      if (!token) return;
      const headers = authHeaders(token);
      const [cartResp, ordersResp] = await Promise.all([
        fetch(apiUrl("/api/cart"), { headers }),
        fetch(apiUrl("/api/orders"), { headers }),
      ]);
      if (cartResp.ok) setCart(await cartResp.json());
      if (ordersResp.ok) setOrders(await ordersResp.json());
    },
    [authHeaders]
  );

  const handleLogout = useCallback(() => {
    localStorage.removeItem(TOKEN_STORAGE_KEY);
    setAuthToken("");
    setActiveProfile(null);
    setCart(null);
    setOrders([]);
  }, []);

  const handleAuthSuccess = useCallback(
    async (token: string, user: UserProfile) => {
      localStorage.setItem(TOKEN_STORAGE_KEY, token);
      setAuthToken(token);
      setActiveProfile(user);
      await fetchCartAndOrders(token);
    },
    [fetchCartAndOrders]
  );

  useEffect(() => {
    (async () => {
      if (!authToken) {
        setCheckingSession(false);
        return;
      }
      try {
        const resp = await fetch(apiUrl("/api/profile"), {
          headers: authHeaders(authToken),
        });
        if (resp.ok) {
          const user: UserProfile = await resp.json();
          setActiveProfile(user);
          await fetchCartAndOrders(authToken);
        } else {
          handleLogout();
        }
      } catch {
        handleLogout();
      } finally {
        setCheckingSession(false);
      }
    })();
  }, [authToken, authHeaders, fetchCartAndOrders, handleLogout]);

  useEffect(() => {
    if (!authToken || !activeProfile) return;
    const timer = setInterval(() => {
      fetchCartAndOrders(authToken).catch(() => {});
    }, 3000);
    return () => clearInterval(timer);
  }, [authToken, activeProfile, fetchCartAndOrders]);

  const handleUpdateProfile = async (updates: Partial<UserProfile>) => {
    if (!authToken) return;
    const resp = await fetch(apiUrl("/api/profile"), {
      method: "PUT",
      headers: {
        "Content-Type": "application/json",
        ...authHeaders(authToken),
      },
      body: JSON.stringify(updates),
    });
    if (resp.ok) {
      const updated: UserProfile = await resp.json();
      setActiveProfile(updated);
      await fetchCartAndOrders(authToken);
    }
  };

  const handleRemoveItem = async (dishId: string) => {
    if (!authToken) return;
    const resp = await fetch(apiUrl(`/api/cart/items/${dishId}`), {
      method: "DELETE",
      headers: authHeaders(authToken),
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.cart) setCart(data.cart);
    }
  };

  const handleClearCart = async () => {
    if (!authToken) return;
    const resp = await fetch(apiUrl("/api/cart"), {
      method: "DELETE",
      headers: authHeaders(authToken),
    });
    if (resp.ok) {
      const data = await resp.json();
      if (data.cart) setCart(data.cart);
    }
  };

  const handleCheckout = async () => {
    if (!authToken) return;
    const resp = await fetch(apiUrl("/api/orders/checkout"), {
      method: "POST",
      headers: authHeaders(authToken),
    });
    if (resp.ok) {
      await fetchCartAndOrders(authToken);
    }
  };

  const handleCancelOrder = async (orderId: string) => {
    if (!authToken) return;
    const resp = await fetch(apiUrl(`/api/orders/${orderId}/cancel`), {
      method: "POST",
      headers: authHeaders(authToken),
    });
    if (resp.ok) {
      await fetchCartAndOrders(authToken);
    }
  };

  const handleRefreshOrders = async () => {
    if (!authToken) return;
    await fetchCartAndOrders(authToken);
  };

  if (checkingSession) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-100 text-sm text-slate-500">
        Loading Twiggy Genie...
      </div>
    );
  }

  if (!authToken || !activeProfile) {
    return <AuthScreen onAuthSuccess={handleAuthSuccess} />;
  }

  return (
    <div className="min-h-screen bg-slate-100 text-slate-900">
      <ProfileBar
        activeProfile={activeProfile}
        onUpdateProfile={handleUpdateProfile}
        onLogout={handleLogout}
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
            onRefreshAll={() => fetchCartAndOrders(authToken)}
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
            onAdvanceSimulator={handleRefreshOrders}
          />
        </div>
      </main>
    </div>
  );
}

export default App;
