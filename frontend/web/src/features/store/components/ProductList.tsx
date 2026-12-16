'use client';

import type { StoreProduct } from '../types';
import { ProductCard } from './ProductCard';

interface ProductListProps {
  items: StoreProduct[];
  savedIds: string[];
  compareIds: string[];
  addingProductId: string | null;
  onToggleSaved: (productId: string) => void;
  onToggleCompare: (productId: string) => void;
  onAddToCart: (productId: string) => void;
}

export function ProductList({ items, savedIds, compareIds, addingProductId, onToggleSaved, onToggleCompare, onAddToCart }: ProductListProps) {
  return (
    <>
      <section className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
        {items.map((product) => (
          <ProductCard
            key={product.id}
            product={product}
            isSaved={savedIds.includes(product.id)}
            inCompare={compareIds.includes(product.id)}
            isAdding={addingProductId === product.id}
            onToggleSaved={onToggleSaved}
            onToggleCompare={onToggleCompare}
            onAddToCart={onAddToCart}
          />
        ))}
      </section>

      {compareIds.length > 0 ? (
        <section className="rounded-xl border border-blue-200 bg-blue-50 p-4">
          <h3 className="text-sm font-semibold text-blue-900">Compare tray</h3>
          <p className="mt-1 text-sm text-blue-800">Selected products: {compareIds.length} (max 3)</p>
        </section>
      ) : null}
    </>
  );
}
