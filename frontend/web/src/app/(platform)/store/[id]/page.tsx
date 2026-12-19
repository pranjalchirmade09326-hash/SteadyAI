'use client';

import { useCallback, useEffect, useMemo, useState } from 'react';
import Link from 'next/link';
import { useParams } from 'next/navigation';
import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import { addStoreCartItem, getStoreProducts } from '@/features/store/api';
import type { StoreProduct } from '@/features/store/types';

function priceLabel(product: StoreProduct): string {
  if (typeof product.priceCents !== 'number') return 'Price unavailable';
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: product.currency || 'USD' }).format(product.priceCents / 100);
}

export default function StoreProductDetailsPage() {
  const { id } = useParams<{ id: string }>();
  const { token } = useAuth();
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);
  const [product, setProduct] = useState<StoreProduct | null>(null);
  const [related, setRelated] = useState<StoreProduct[]>([]);
  const [activeImage, setActiveImage] = useState('');
  const [quantity, setQuantity] = useState(1);
  const [loading, setLoading] = useState(true);
  const [adding, setAdding] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const [detail, products] = await Promise.all([
        api.get<StoreProduct>(`/api/store/products/${id}`),
        getStoreProducts(api)
      ]);
      setProduct(detail);
      setActiveImage(detail.imageUrl || detail.imageGallery?.[0] || '');
      setRelated(products.filter((item) => item.id !== detail.id && item.category === detail.category).slice(0, 3));
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load this product.');
    } finally {
      setLoading(false);
    }
  }, [api, id]);

  useEffect(() => { void load(); }, [load]);

  async function addToCart(item: StoreProduct, amount = 1) {
    setAdding(true);
    setError(null);
    setMessage(null);
    try {
      await addStoreCartItem(api, item.id, amount);
      setMessage(`${item.name} added to your cart.`);
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not add that item to your cart.');
    } finally {
      setAdding(false);
    }
  }

  if (loading) return <main className="mx-auto max-w-6xl animate-pulse space-y-4 px-4 py-8"><div className="h-8 w-40 rounded bg-[#ead9ca]" /><div className="h-96 rounded-3xl bg-white" /></main>;
  if (!product) return <main className="mx-auto max-w-4xl px-4 py-10"><div role="alert" className="rounded-3xl bg-white p-8 text-center text-[#5f5145]">{error || 'Product not found.'}<p><Link href="/store" className="mt-4 inline-block font-semibold text-[#7a4b28]">Return to the store</Link></p></div></main>;

  const gallery = [...new Set([product.imageUrl, ...(product.imageGallery ?? [])].filter((image): image is string => Boolean(image)))];
  return (
    <main className="mx-auto w-full max-w-6xl space-y-6 px-4 py-6 sm:px-6 lg:px-8">
      <Link href="/store" className="inline-flex rounded-full border border-[#d8c4b3] bg-white px-4 py-2 text-sm font-semibold text-[#4e4035] hover:bg-[#fffaf5]">← Store</Link>
      {error ? <p role="alert" className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-800">{error}</p> : null}
      {message ? <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">{message} <Link href="/store/cart" className="font-semibold underline">View cart</Link></p> : null}
      <article className="grid gap-8 rounded-3xl border border-[#ead9ca] bg-white p-5 shadow-sm sm:p-8 lg:grid-cols-2">
        <div>
          <div className="aspect-square overflow-hidden rounded-2xl bg-[#f3e7da]">
            {activeImage ? <img src={activeImage} alt={product.name} className="h-full w-full object-cover" /> : <div className="flex h-full items-center justify-center text-sm text-[#7a4b28]">Product image unavailable</div>}
          </div>
          {gallery.length > 1 ? <div className="mt-3 flex gap-2 overflow-x-auto">{gallery.map((image) => <button key={image} type="button" aria-label="Show product image" onClick={() => setActiveImage(image)} className={`h-16 w-16 shrink-0 overflow-hidden rounded-xl border-2 ${activeImage === image ? 'border-[#7a4b28]' : 'border-transparent'}`}><img src={image} alt="" className="h-full w-full object-cover" /></button>)}</div> : null}
        </div>
        <div className="flex flex-col">
          <p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">{product.category?.replaceAll('_', ' ').toLowerCase() || 'Wellness'}</p>
          <h1 className="mt-2 text-3xl font-bold tracking-tight text-[#1d140d] sm:text-4xl">{product.name}</h1>
          <p className="mt-3 text-sm leading-6 text-[#5f5145]">★ {product.rating?.toFixed(1) ?? '4.8'} <span className="text-[#7a4b28]">({product.reviewCount ?? 0} reviews)</span></p>
          <p className="mt-5 text-2xl font-bold text-[#1d140d]">{priceLabel(product)}</p>
          <p className="mt-5 text-sm leading-7 text-[#5f5145]">{product.description}</p>
          {product.benefits?.length ? <div className="mt-6"><h2 className="font-semibold text-[#1d140d]">Why it may fit your routine</h2><ul className="mt-2 space-y-2">{product.benefits.map((benefit) => <li key={benefit} className="flex gap-2 text-sm text-[#5f5145]"><span aria-hidden="true" className="text-[#7a4b28]">•</span>{benefit}</li>)}</ul></div> : null}
          {product.materials ? <p className="mt-5 text-sm text-[#5f5145]"><strong className="text-[#1d140d]">Materials / format:</strong> {product.materials}</p> : null}
          <div className="mt-auto flex flex-wrap items-end gap-3 pt-8">
            <label className="text-sm font-semibold text-[#4e4035]">Quantity<select value={quantity} onChange={(event) => setQuantity(Number(event.target.value))} className="mt-1 block rounded-xl border border-[#ead9ca] bg-white px-3 py-2.5">{Array.from({ length: 10 }, (_, index) => <option key={index + 1} value={index + 1}>{index + 1}</option>)}</select></label>
            <button type="button" disabled={adding} onClick={() => void addToCart(product, quantity)} className="flex-1 rounded-xl bg-[#1d140d] px-5 py-3 text-sm font-semibold text-white hover:bg-[#7a4b28] disabled:opacity-60">{adding ? 'Adding…' : 'Add to cart'}</button>
            <Link href="/store/cart" className="rounded-xl border border-[#d8c4b3] px-5 py-3 text-sm font-semibold text-[#4e4035] hover:bg-[#fffaf5]">View cart</Link>
          </div>
          <p className="mt-4 text-xs text-[#7a4b28]">Demo checkout only. No payment is processed.</p>
        </div>
      </article>

      {related.length ? <section><h2 className="mb-4 text-2xl font-bold text-[#1d140d]">Related products</h2><div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{related.map((item) => <article key={item.id} className="overflow-hidden rounded-2xl border border-[#ead9ca] bg-white"><Link href={`/store/${item.id}`}><div className="h-40 bg-[#f3e7da]">{item.imageUrl ? <img src={item.imageUrl} alt="" className="h-full w-full object-cover" /> : null}</div><div className="p-4"><h3 className="font-semibold text-[#1d140d]">{item.name}</h3><p className="mt-1 text-sm text-[#5f5145]">{priceLabel(item)}</p></div></Link><button type="button" disabled={adding} onClick={() => void addToCart(item)} className="mx-4 mb-4 rounded-lg border border-[#d8c4b3] px-3 py-2 text-sm font-semibold text-[#4e4035] hover:bg-[#fffaf5]">Add to cart</button></article>)}</div></section> : null}
    </main>
  );
}
