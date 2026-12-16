'use client';

import Link from 'next/link';
import type { StoreProduct } from '../types';

interface ProductCardProps {
  product: StoreProduct;
  isSaved: boolean;
  inCompare: boolean;
  isAdding: boolean;
  onToggleSaved: (productId: string) => void;
  onToggleCompare: (productId: string) => void;
  onAddToCart: (productId: string) => void;
}

const categoryPhotos: Record<NonNullable<StoreProduct['category']>, string> = {
  NUTRITION: 'https://images.unsplash.com/photo-1490645935967-10de6ba17061?auto=format&fit=crop&w=960&q=85',
  HYDRATION: 'https://images.unsplash.com/photo-1602143407151-7111542de6e8?auto=format&fit=crop&w=960&q=85',
  FITNESS_EQUIPMENT: 'https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=960&q=85',
  WELLNESS_ESSENTIALS: 'https://images.unsplash.com/photo-1517842645767-c639042777db?auto=format&fit=crop&w=960&q=85',
  HEALTHY_LIFESTYLE: 'https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=960&q=85',
  RECOVERY_SELF_CARE: 'https://images.unsplash.com/photo-1599058945522-28d584b6f0ff?auto=format&fit=crop&w=960&q=85'
};

function formatPrice(priceCents?: number, currency?: string): string {
  if (typeof priceCents !== 'number') return 'Price unavailable';
  return new Intl.NumberFormat('en-US', { style: 'currency', currency: currency || 'USD' }).format(priceCents / 100);
}

function categoryName(category?: StoreProduct['category']): string {
  return (category || 'HEALTHY_LIFESTYLE').replaceAll('_', ' ').toLowerCase();
}

export function ProductCard({ product, isSaved, inCompare, isAdding, onToggleSaved, onToggleCompare, onAddToCart }: ProductCardProps) {
  return (
    <article className="group overflow-hidden rounded-3xl border border-[#ead9ca] bg-white shadow-sm transition hover:-translate-y-0.5 hover:shadow-lg">
      <Link href={`/store/${product.id}`} className="relative block h-52 overflow-hidden bg-[#f3e7da]">
        <img src={product.imageUrl || categoryPhotos[product.category || 'HEALTHY_LIFESTYLE']} alt={product.name} className="h-full w-full object-cover transition duration-500 group-hover:scale-105" />
        <span className="absolute left-4 top-4 rounded-full bg-white/95 px-3 py-1 text-xs font-semibold capitalize text-[#4e4035]">{categoryName(product.category)}</span>
        {product.isNewArrival ? <span className="absolute right-4 top-4 rounded-full bg-[#1d140d] px-3 py-1 text-xs font-semibold text-white">New</span> : null}
      </Link>
      <div className="space-y-3 p-5">
        <div className="flex items-start justify-between gap-3">
          <div><Link href={`/store/${product.id}`} className="font-bold leading-6 text-[#1d140d] hover:text-[#7a4b28]">{product.name}</Link><p className="mt-1 text-xs text-[#7a4b28]">★ {product.rating?.toFixed(1) ?? '4.8'} <span className="text-[#5f5145]">({product.reviewCount ?? 0} reviews)</span></p></div>
          <span className="shrink-0 text-lg font-bold text-[#1d140d]">{formatPrice(product.priceCents, product.currency)}</span>
        </div>
        <p className="line-clamp-2 min-h-10 text-sm leading-5 text-[#5f5145]">{product.description}</p>
        <div className="flex gap-2">
          <button type="button" onClick={() => onAddToCart(product.id)} disabled={isAdding} className="flex-1 rounded-xl bg-[#1d140d] px-3 py-2.5 text-sm font-semibold text-white transition hover:bg-[#7a4b28] disabled:cursor-wait disabled:opacity-60">{isAdding ? 'Adding...' : 'Add to cart'}</button>
          <Link href={`/store/${product.id}`} className="rounded-xl border border-[#d8c4b3] px-3 py-2.5 text-sm font-semibold text-[#4e4035] hover:bg-[#fffaf5]">Details</Link>
        </div>
        <div className="flex items-center justify-between border-t border-[#f3e7da] pt-3">
          <button type="button" onClick={() => onToggleSaved(product.id)} aria-pressed={isSaved} className="text-xs font-semibold text-[#7a4b28] hover:underline">{isSaved ? 'Saved' : 'Save item'}</button>
          <button type="button" onClick={() => onToggleCompare(product.id)} aria-pressed={inCompare} className="text-xs font-semibold text-[#7a4b28] hover:underline">{inCompare ? 'In compare' : 'Compare'}</button>
        </div>
      </div>
    </article>
  );
}
