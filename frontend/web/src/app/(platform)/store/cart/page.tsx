'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { getStoreCart, getStoreOrderHistory, removeStoreCartItem, updateStoreCartItem } from '@/features/store/api';
import type { StoreCartResponse, StoreOrder } from '@/features/store/types';

function money(cents: number, currency = 'USD') {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(cents / 100);
}

export default function StoreCartPage() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [cart, setCart] = useState<StoreCartResponse | null>(null);
  const [orders, setOrders] = useState<StoreOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [busyItem, setBusyItem] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [nextCart, history] = await Promise.all([getStoreCart(api), getStoreOrderHistory(api)]);
      setCart(nextCart);
      setOrders(history.items);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load your cart.');
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => { void load(); }, [load]);

  async function changeQuantity(productId: string, quantity: number) {
    setBusyItem(productId);
    setError(null);
    try {
      if (quantity === 0) await removeStoreCartItem(api, productId);
      else await updateStoreCartItem(api, productId, quantity);
      setCart(await getStoreCart(api));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update your cart.');
    } finally {
      setBusyItem(null);
    }
  }

  return (
    <main className="mx-auto w-full max-w-6xl space-y-8 px-4 py-6 sm:px-6 lg:px-8">
      <header className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Your selections</p><h1 className="mt-1 text-3xl font-bold text-[#1d140d]">Shopping cart</h1></div>
        <Link href="/store" className="text-sm font-semibold text-[#7a4b28] hover:underline">Continue browsing</Link>
      </header>
      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p> : null}
      {loading ? <div className="h-56 animate-pulse rounded-3xl bg-white" /> : null}
      {!loading && cart?.items.length === 0 ? (
        <section className="rounded-3xl border border-dashed border-[#d8c4b3] bg-white px-6 py-14 text-center">
          <h2 className="text-2xl font-bold text-[#1d140d]">Your cart is taking a breather</h2>
          <p className="mt-2 text-sm text-[#5f5145]">Explore practical tools and wellness essentials when you’re ready.</p>
          <Link href="/store" className="mt-5 inline-flex rounded-xl bg-[#1d140d] px-5 py-3 text-sm font-semibold text-white hover:bg-[#7a4b28]">Browse the store</Link>
        </section>
      ) : null}
      {!loading && cart && cart.items.length > 0 ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_320px]">
          <section className="space-y-3">
            {cart.items.map((item) => (
              <article key={item.id} className="flex flex-col gap-4 rounded-2xl border border-[#ead9ca] bg-white p-4 sm:flex-row sm:items-center">
                <Link href={`/store/${item.product.id}`} className="h-24 w-full shrink-0 overflow-hidden rounded-xl bg-[#f3e7da] sm:w-24">
                  {item.product.imageUrl ? <img src={item.product.imageUrl} alt="" className="h-full w-full object-cover" /> : null}
                </Link>
                <div className="min-w-0 flex-1"><Link href={`/store/${item.product.id}`} className="font-semibold text-[#1d140d] hover:text-[#7a4b28]">{item.product.name}</Link><p className="mt-1 text-sm text-[#5f5145]">{money(item.product.priceCents ?? 0, item.product.currency)}</p></div>
                <div className="flex items-center justify-between gap-5 sm:justify-end">
                  <div className="inline-flex items-center rounded-xl border border-[#ead9ca]">
                    <button type="button" disabled={busyItem === item.productId} onClick={() => void changeQuantity(item.productId, item.quantity - 1)} aria-label="Decrease quantity" className="px-3 py-2 text-[#4e4035] hover:bg-[#fffaf5]">−</button>
                    <span className="min-w-8 text-center text-sm font-semibold">{item.quantity}</span>
                    <button type="button" disabled={busyItem === item.productId || item.quantity >= 20} onClick={() => void changeQuantity(item.productId, item.quantity + 1)} aria-label="Increase quantity" className="px-3 py-2 text-[#4e4035] hover:bg-[#fffaf5]">+</button>
                  </div>
                  <button type="button" disabled={busyItem === item.productId} onClick={() => void changeQuantity(item.productId, 0)} className="text-sm font-semibold text-red-700 hover:underline">Remove</button>
                </div>
                <p className="text-right font-bold text-[#1d140d] sm:w-24">{money((item.product.priceCents ?? 0) * item.quantity, item.product.currency)}</p>
              </article>
            ))}
          </section>
          <aside className="h-fit rounded-2xl border border-[#ead9ca] bg-white p-5 shadow-sm">
            <h2 className="text-lg font-bold text-[#1d140d]">Order summary</h2>
            <div className="mt-4 flex justify-between text-sm text-[#5f5145]"><span>Subtotal</span><span>{money(cart.subtotalCents)}</span></div>
            <div className="mt-2 flex justify-between text-sm text-[#5f5145]"><span>Delivery</span><span>Included in demo</span></div>
            <div className="mt-4 border-t border-[#ead9ca] pt-4"><div className="flex justify-between font-bold text-[#1d140d]"><span>Total</span><span>{money(cart.totalCents)}</span></div><p className="mt-2 text-xs leading-5 text-[#7a4b28]">Demo checkout only. No payment is processed.</p></div>
            <Link href="/store/checkout" className="mt-5 block rounded-xl bg-[#1d140d] px-4 py-3 text-center text-sm font-semibold text-white hover:bg-[#7a4b28]">Continue to checkout</Link>
          </aside>
        </div>
      ) : null}

      <section>
        <div className="mb-4"><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Past purchases</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">Order history</h2></div>
        {orders.length === 0 ? <p className="rounded-2xl border border-[#ead9ca] bg-white p-5 text-sm text-[#5f5145]">Your completed demo orders will appear here.</p> : (
          <div className="space-y-3">{orders.map((order) => <article key={order.orderId} className="rounded-2xl border border-[#ead9ca] bg-white p-4">
            <div className="flex flex-wrap items-center justify-between gap-2"><p className="text-sm font-semibold text-[#1d140d]">Order {order.orderId.slice(0, 8).toUpperCase()}</p><span className="rounded-full bg-[#fffaf5] px-3 py-1 text-xs font-semibold text-[#7a4b28]">{order.status.toLowerCase()} · demo</span></div>
            <p className="mt-1 text-xs text-[#5f5145]">{new Date(order.createdAt).toLocaleString()} · {order.items.length} item{order.items.length === 1 ? '' : 's'} · {money(order.totalCents)}</p>
            <ul className="mt-3 flex flex-wrap gap-x-4 gap-y-1 text-sm text-[#5f5145]">{order.items.map((item) => <li key={item.id}>{item.product.name} × {item.quantity}</li>)}</ul>
          </article>)}</div>
        )}
      </section>
    </main>
  );
}
