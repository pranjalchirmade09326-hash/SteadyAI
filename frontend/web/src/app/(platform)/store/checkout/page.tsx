'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { checkoutStoreCart, getStoreCart } from '@/features/store/api';
import type { StoreCartResponse, StoreCheckoutInput } from '@/features/store/types';

const initialForm: StoreCheckoutInput = {
  customerName: '',
  customerEmail: '',
  deliveryAddress: '',
  deliveryCity: '',
  deliveryPostalCode: '',
  deliveryCountry: ''
};

function money(cents: number) {
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(cents / 100);
}

export default function StoreCheckoutPage() {
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [cart, setCart] = useState<StoreCartResponse | null>(null);
  const [form, setForm] = useState(initialForm);
  const [loading, setLoading] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [confirmation, setConfirmation] = useState<{ orderId: string; totalCents: number; message: string } | null>(null);

  const loadCart = useCallback(async () => {
    try {
      setCart(await getStoreCart(api));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load your cart.');
    } finally {
      setLoading(false);
    }
  }, [api]);

  useEffect(() => { void loadCart(); }, [loadCart]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setSubmitting(true);
    setError(null);
    try {
      const result = await checkoutStoreCart(api, form);
      setConfirmation(result);
      setCart({ items: [], subtotalCents: 0, totalCents: 0 });
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Checkout could not be completed.');
    } finally {
      setSubmitting(false);
    }
  }

  if (confirmation) {
    return (
      <main className="mx-auto max-w-2xl px-4 py-12">
        <section className="rounded-3xl border border-emerald-200 bg-white p-7 text-center shadow-sm sm:p-10">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-emerald-700">Order confirmed</p>
          <h1 className="mt-2 text-3xl font-bold text-[#1d140d]">Thanks, {form.customerName.split(' ')[0]}.</h1>
          <p className="mt-3 text-sm leading-6 text-[#5f5145]">{confirmation.message}</p>
          <p className="mt-4 rounded-xl bg-[#fffaf5] p-4 text-sm text-[#4e4035]">Order {confirmation.orderId.slice(0, 8).toUpperCase()} · {money(confirmation.totalCents)}</p>
          <p className="mt-3 text-xs text-[#7a4b28]">Payment status: not processed. This demonstration does not collect payment details.</p>
          <div className="mt-6 flex flex-wrap justify-center gap-3"><Link href="/store/cart" className="rounded-xl border border-[#d8c4b3] px-4 py-2.5 text-sm font-semibold text-[#4e4035]">View order history</Link><Link href="/store" className="rounded-xl bg-[#1d140d] px-4 py-2.5 text-sm font-semibold text-white">Continue browsing</Link></div>
        </section>
      </main>
    );
  }

  const field = (key: keyof StoreCheckoutInput, label: string, type = 'text') => (
    <label key={key} className="text-sm font-medium text-[#4e4035]">{label}<input required type={type} autoComplete={key} maxLength={160} value={form[key]} onChange={(event) => setForm((current) => ({ ...current, [key]: event.target.value }))} className="mt-1 w-full rounded-xl border border-[#ead9ca] px-3 py-2.5 outline-none focus:border-[#8a4b22] focus:ring-2 focus:ring-[#8a4b22]/20" /></label>
  );

  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <header><Link href="/store/cart" className="text-sm font-semibold text-[#7a4b28]">← Back to cart</Link><h1 className="mt-2 text-3xl font-bold text-[#1d140d]">Delivery details</h1><p className="mt-1 text-sm text-[#5f5145]">Secure demo checkout · no payment details required.</p></header>
      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p> : null}
      {loading ? <div className="h-48 animate-pulse rounded-3xl bg-white" /> : cart?.items.length ? (
        <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_360px]">
          <form onSubmit={submit} className="space-y-5 rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-7">
            <h2 className="text-lg font-bold text-[#1d140d]">Customer & delivery information</h2>
            <div className="grid gap-4 sm:grid-cols-2">
              {field('customerName', 'Full name', 'name')}
              {field('customerEmail', 'Email address', 'email')}
              <div className="sm:col-span-2">{field('deliveryAddress', 'Street address', 'street-address')}</div>
              {field('deliveryCity', 'City', 'address-level2')}
              {field('deliveryPostalCode', 'Postal code', 'postal-code')}
              <div className="sm:col-span-2">{field('deliveryCountry', 'Country / region', 'country-name')}</div>
            </div>
            <div className="rounded-xl border border-[#ead9ca] bg-[#fffaf5] p-4 text-sm text-[#5f5145]">This demo order is saved to your account as pending. No payment is collected and no real shipment is initiated.</div>
            <button type="submit" disabled={submitting} className="w-full rounded-xl bg-[#1d140d] px-5 py-3 text-sm font-semibold text-white hover:bg-[#7a4b28] disabled:opacity-60">{submitting ? 'Confirming…' : 'Confirm demo order'}</button>
          </form>
          <aside className="h-fit rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm">
            <h2 className="font-bold text-[#1d140d]">Order summary</h2>
            <ul className="mt-4 space-y-3">{cart.items.map((item) => <li key={item.id} className="flex justify-between gap-3 text-sm"><span className="text-[#5f5145]">{item.product.name} × {item.quantity}</span><span className="font-semibold text-[#1d140d]">{money((item.product.priceCents ?? 0) * item.quantity)}</span></li>)}</ul>
            <div className="mt-4 border-t border-[#ead9ca] pt-4"><div className="flex justify-between font-bold text-[#1d140d]"><span>Total</span><span>{money(cart.totalCents)}</span></div><p className="mt-2 text-xs text-[#7a4b28]">Demo checkout · payment not processed</p></div>
          </aside>
        </div>
      ) : !loading ? <section className="rounded-3xl border border-[#ead9ca] bg-white p-8 text-center"><h2 className="text-xl font-bold text-[#1d140d]">Your cart is empty</h2><Link href="/store" className="mt-4 inline-block font-semibold text-[#7a4b28]">Browse wellness products</Link></section> : null}
    </main>
  );
}
