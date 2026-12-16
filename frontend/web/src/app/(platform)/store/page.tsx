'use client';

import { useEffect, useMemo, useState } from 'react';

import { useAuth } from '@/auth';
import { createApiClient } from '@/lib/api';
import Link from 'next/link';
import {
  addStoreCartItem,
  addStoreWishlistItem,
  createCoachFeedbackRequest,
  getStoreCart,
  getStoreProducts,
  getStoreWishlist,
  listMyCoachFeedbackRequests,
  removeStoreWishlistItem,
  ProductList,
  type CoachFeedbackRequestItem,
  type StoreProduct
} from '@/features/store';

type StoreCategory = 'ALL' | NonNullable<StoreProduct['category']>;

function inferCategory(product: StoreProduct): StoreCategory {
  return product.category || 'HEALTHY_LIFESTYLE';
}

function sortProducts(items: StoreProduct[], mode: 'popular' | 'price-low' | 'price-high'): StoreProduct[] {
  const next = [...items];
  if (mode === 'price-low') next.sort((a, b) => (a.priceCents ?? 0) - (b.priceCents ?? 0));
  if (mode === 'price-high') next.sort((a, b) => (b.priceCents ?? 0) - (a.priceCents ?? 0));
  if (mode === 'popular') next.sort((a, b) => (b.reviewCount ?? 0) - (a.reviewCount ?? 0));
  return next;
}

export default function StorePage() {
  const { token } = useAuth();
  const [products, setProducts] = useState<StoreProduct[]>([]);
  const [isLoading, setIsLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState('');
  const [category, setCategory] = useState<StoreCategory>('ALL');
  const [sortMode, setSortMode] = useState<'popular' | 'price-low' | 'price-high'>('popular');
  const [savedIds, setSavedIds] = useState<string[]>([]);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [cartCount, setCartCount] = useState(0);
  const [cartMessage, setCartMessage] = useState<string | null>(null);
  const [addingProductId, setAddingProductId] = useState<string | null>(null);
  const [coachTopic, setCoachTopic] = useState('');
  const [coachContext, setCoachContext] = useState('');
  const [coachOutcome, setCoachOutcome] = useState('');
  const [selectedCoachProductId, setSelectedCoachProductId] = useState('');
  const [isCoachSubmitting, setIsCoachSubmitting] = useState(false);
  const [coachMessage, setCoachMessage] = useState<string | null>(null);
  const [coachError, setCoachError] = useState<string | null>(null);
  const [coachRequests, setCoachRequests] = useState<CoachFeedbackRequestItem[]>([]);
  const api = useMemo(() => createApiClient(token ?? undefined), [token]);

  useEffect(() => {
    let isMounted = true;

    async function loadProducts() {
      try {
        setIsLoading(true);
        setError(null);
        const items = await getStoreProducts(api);
        if (isMounted) {
          if (items.length > 0) {
            setProducts(items);
          } else {
            setProducts([]);
          }
        }
      } catch (err) {
        if (isMounted) {
          setError(err instanceof Error ? err.message : 'Failed to load products');
          setProducts([]);
        }
      } finally {
        if (isMounted) {
          setIsLoading(false);
        }
      }
    }

    void loadProducts();
    return () => {
      isMounted = false;
    };
  }, [api]);

  useEffect(() => {
    let active = true;
    getStoreCart(api)
      .then((cart) => { if (active) setCartCount(cart.items.reduce((count, item) => count + item.quantity, 0)); })
      .catch(() => { if (active) setCartCount(0); });
    return () => { active = false; };
  }, [api]);

  useEffect(() => {
    let active = true;
    getStoreWishlist(api)
      .then((wishlist) => { if (active) setSavedIds(wishlist.items.map((item) => item.productId)); })
      .catch((cause) => {
        if (active) setError(cause instanceof Error ? cause.message : 'Failed to load your wishlist');
      });
    return () => { active = false; };
  }, [api]);

  useEffect(() => {
    let isMounted = true;
    async function loadCoachRequests() {
      try {
        const data = await listMyCoachFeedbackRequests(api);
        if (isMounted) {
          setCoachRequests(Array.isArray(data.items) ? data.items : []);
        }
      } catch {
        if (isMounted) {
          setCoachRequests([]);
        }
      }
    }
    void loadCoachRequests();
    return () => {
      isMounted = false;
    };
  }, [api]);

  const displayedProducts = useMemo(() => {
    const normalizedQuery = query.trim().toLowerCase();
    const filtered = products.filter((product) => {
      if (category !== 'ALL' && inferCategory(product) !== category) {
        return false;
      }
      if (!normalizedQuery) {
        return true;
      }
      const content = `${product.name} ${product.description} ${product.whoItsFor}`.toLowerCase();
      return content.includes(normalizedQuery);
    });
    return sortProducts(filtered, sortMode);
  }, [products, category, query, sortMode]);

  const featuredProducts = displayedProducts.filter((product) => product.isFeatured);
  const newArrivals = displayedProducts.filter((product) => product.isNewArrival);
  const coachProducts = useMemo(
    () =>
      products.filter((product) => {
        const content = `${product.name} ${product.description}`.toLowerCase();
        return content.includes('coach') || content.includes('review') || content.includes('plan');
      }),
    [products]
  );

  useEffect(() => {
    if (!selectedCoachProductId && coachProducts.length > 0) {
      setSelectedCoachProductId(coachProducts[0].id);
    }
  }, [coachProducts, selectedCoachProductId]);

  async function toggleSaved(productId: string) {
    const isSaved = savedIds.includes(productId);
    setError(null);
    try {
      if (isSaved) {
        await removeStoreWishlistItem(api, productId);
        setSavedIds((current) => current.filter((id) => id !== productId));
        setCartMessage('Removed from your wishlist.');
      } else {
        await addStoreWishlistItem(api, productId);
        setSavedIds((current) => current.includes(productId) ? current : [...current, productId]);
        setCartMessage('Saved to your wishlist.');
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not update your wishlist.');
    }
  }

  function toggleCompare(productId: string) {
    setCompareIds((current) => {
      if (current.includes(productId)) {
        return current.filter((x) => x !== productId);
      }
      if (current.length >= 3) {
        return current;
      }
      return [...current, productId];
    });
  }

  async function submitCoachRequest() {
    setCoachError(null);
    setCoachMessage(null);
    if (!selectedCoachProductId) {
      setCoachError('Select a coach service product.');
      return;
    }
    if (coachTopic.trim().length < 5) {
      setCoachError('Topic must be at least 5 characters.');
      return;
    }

    try {
      setIsCoachSubmitting(true);
      const response = await createCoachFeedbackRequest(api, {
        productId: selectedCoachProductId,
        topic: coachTopic.trim(),
        context: coachContext.trim() || undefined,
        preferredOutcome: coachOutcome.trim() || undefined
      });
      setCoachMessage(response.message || 'Request submitted.');
      setCoachTopic('');
      setCoachContext('');
      setCoachOutcome('');
      const latest = await listMyCoachFeedbackRequests(api);
      setCoachRequests(Array.isArray(latest.items) ? latest.items : []);
    } catch (err) {
      setCoachError(err instanceof Error ? err.message : 'Failed to submit request.');
    } finally {
      setIsCoachSubmitting(false);
    }
  }

  async function addToCart(productId: string) {
    setAddingProductId(productId);
    setCartMessage(null);
    setError(null);
    try {
      await addStoreCartItem(api, productId);
      const cart = await getStoreCart(api);
      setCartCount(cart.items.reduce((count, item) => count + item.quantity, 0));
      setCartMessage('Added to your cart.');
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not add that item to your cart.');
    } finally {
      setAddingProductId(null);
    }
  }

  return (
    <main className="flex min-h-screen w-full flex-col gap-6 px-4 py-6 sm:px-6 lg:px-8 xl:px-10 2xl:px-12">
      <header className="rounded-3xl border border-[#ead9ca] bg-[#fffaf5] p-6 shadow-sm sm:p-9">
        <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
          <div className="max-w-2xl">
            <p className="text-xs font-bold uppercase tracking-[0.22em] text-[#8a4b22]">Thoughtful tools for your routine</p>
            <h1 className="mt-2 text-3xl font-bold tracking-tight text-[#1d140d] sm:text-4xl">Wellness, made practical</h1>
            <p className="mt-3 text-sm leading-6 text-[#5f5145]">Explore carefully chosen nutrition, movement, recovery, and everyday wellness essentials at your own pace.</p>
            <p className="mt-3 text-xs font-medium text-[#7a4b28]">Demo checkout only · No payment is processed</p>
          </div>
          <Link href="/store/cart" className="inline-flex shrink-0 items-center justify-center gap-2 rounded-xl bg-[#1d140d] px-5 py-3 text-sm font-semibold text-white hover:bg-[#7a4b28]">Cart <span className="rounded-full bg-white/[0.15] px-2 py-0.5">{cartCount}</span></Link>
        </div>
      </header>

      <section className="grid gap-3 rounded-xl border border-gray-200 bg-white p-4 md:grid-cols-3">
        <label className="md:col-span-2">
          <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Search</span>
          <input
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            placeholder="Search by goal, format, or use case"
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          />
        </label>
        <label>
          <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Sort</span>
          <select
            value={sortMode}
            onChange={(event) => setSortMode(event.target.value as typeof sortMode)}
            className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
          >
            <option value="popular">Popularity</option>
            <option value="price-low">Price: low to high</option>
            <option value="price-high">Price: high to low</option>
          </select>
        </label>
        <div className="md:col-span-3 flex flex-wrap gap-2">
          {(['ALL', 'NUTRITION', 'HYDRATION', 'FITNESS_EQUIPMENT', 'WELLNESS_ESSENTIALS', 'HEALTHY_LIFESTYLE', 'RECOVERY_SELF_CARE'] as const).map((item) => (
            <button
              key={item}
              type="button"
              onClick={() => setCategory(item)}
              className={`rounded-full border px-3 py-1 text-xs ${
                category === item ? 'border-black bg-black text-white' : 'border-gray-300 text-gray-700'
              }`}
            >
              {item === 'ALL' ? 'All categories' : item.replaceAll('_', ' ').toLowerCase()}
            </button>
          ))}
        </div>
      </section>

      <section className="grid gap-3 md:grid-cols-3">
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm">
          <p className="text-gray-500">Visible products</p>
          <p className="text-xl font-semibold text-gray-900">{displayedProducts.length}</p>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm">
          <p className="text-gray-500">Saved</p>
          <p className="text-xl font-semibold text-gray-900">{savedIds.length}</p>
        </div>
        <div className="rounded-lg border border-gray-200 bg-gray-50 p-3 text-sm">
          <p className="text-gray-500">Compare tray</p>
          <p className="text-xl font-semibold text-gray-900">{compareIds.length} / 3</p>
        </div>
      </section>

      {isLoading ? (
        <p className="text-sm text-gray-600">Loading products...</p>
      ) : null}

      {!isLoading && error ? <p className="rounded-md border border-amber-200 bg-amber-50 p-3 text-sm text-amber-800">{error}</p> : null}

      {cartMessage ? (
        <p role="status" className="rounded-xl border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-800">
          {cartMessage}{cartMessage === 'Added to your cart.' ? <> <Link href="/store/cart" className="font-semibold underline">View cart</Link></> : null}
        </p>
      ) : null}

      {!isLoading && displayedProducts.length === 0 ? (
        <p className="rounded-md border border-gray-200 bg-gray-50 p-4 text-sm text-gray-700">{error ? 'The catalog could not be loaded.' : 'No products match your filters. Try another category or search.'}</p>
      ) : null}

      {!isLoading && featuredProducts.length > 0 ? (
        <section className="space-y-4">
          <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Curated for you</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">Featured picks</h2></div>
          <ProductList items={featuredProducts.slice(0, 3)} savedIds={savedIds} compareIds={compareIds} addingProductId={addingProductId} onToggleSaved={toggleSaved} onToggleCompare={toggleCompare} onAddToCart={(id) => void addToCart(id)} />
        </section>
      ) : null}
      {!isLoading && newArrivals.length > 0 ? (
        <section className="space-y-4">
          <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Just arrived</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">New arrivals</h2></div>
          <ProductList items={newArrivals.slice(0, 3)} savedIds={savedIds} compareIds={compareIds} addingProductId={addingProductId} onToggleSaved={toggleSaved} onToggleCompare={toggleCompare} onAddToCart={(id) => void addToCart(id)} />
        </section>
      ) : null}
      {!isLoading && displayedProducts.length > 0 ? (
        <section className="space-y-4">
          <div><p className="text-xs font-bold uppercase tracking-[0.2em] text-[#8a4b22]">Explore the catalog</p><h2 className="mt-1 text-2xl font-bold text-[#1d140d]">Popular products</h2></div>
          <ProductList items={displayedProducts} savedIds={savedIds} compareIds={compareIds} addingProductId={addingProductId} onToggleSaved={toggleSaved} onToggleCompare={toggleCompare} onAddToCart={(id) => void addToCart(id)} />
        </section>
      ) : null}

      <section className="rounded-xl border border-gray-200 bg-white p-5">
        <header className="mb-3">
          <h2 className="text-lg font-semibold text-gray-900">1:1 Async Coach Feedback</h2>
          <p className="text-sm text-gray-600">
            Submit your topic and context. A coach can review asynchronously and respond in this request thread.
          </p>
        </header>

        <div className="grid gap-3 md:grid-cols-2">
          <label className="md:col-span-2">
            <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Service</span>
            <select
              value={selectedCoachProductId}
              onChange={(event) => setSelectedCoachProductId(event.target.value)}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            >
              {coachProducts.map((product) => (
                <option key={product.id} value={product.id}>
                  {product.name}
                </option>
              ))}
            </select>
          </label>

          <label className="md:col-span-2">
            <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Topic</span>
            <input
              value={coachTopic}
              onChange={(event) => setCoachTopic(event.target.value)}
              placeholder="Example: I missed 4 check-ins this week and want a reset plan."
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
            />
          </label>

          <label>
            <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Context</span>
            <textarea
              value={coachContext}
              onChange={(event) => setCoachContext(event.target.value)}
              rows={4}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
              placeholder="Share recent behavior patterns, blockers, and schedule constraints."
            />
          </label>

          <label>
            <span className="mb-1 block text-xs font-semibold uppercase tracking-wide text-gray-500">Preferred outcome</span>
            <textarea
              value={coachOutcome}
              onChange={(event) => setCoachOutcome(event.target.value)}
              rows={4}
              className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
              placeholder="What would make this coaching response most useful for you?"
            />
          </label>
        </div>

        <div className="mt-3 flex items-center gap-2">
          <button
            type="button"
            onClick={() => void submitCoachRequest()}
            disabled={isCoachSubmitting || coachProducts.length === 0}
            className="rounded-md bg-black px-4 py-2 text-sm font-medium text-white disabled:opacity-60"
          >
            {isCoachSubmitting ? 'Submitting...' : 'Submit feedback request'}
          </button>
          {coachMessage ? <p className="text-sm text-emerald-700">{coachMessage}</p> : null}
          {coachError ? <p className="text-sm text-red-700">{coachError}</p> : null}
        </div>

        <div className="mt-4">
          <h3 className="text-sm font-semibold text-gray-900">Your recent requests</h3>
          {coachRequests.length === 0 ? (
            <p className="mt-2 text-sm text-gray-600">No requests yet.</p>
          ) : (
            <ul className="mt-2 space-y-2">
              {coachRequests.slice(0, 5).map((item) => (
                <li key={item.id} className="rounded-md border border-gray-200 bg-gray-50 p-3 text-sm">
                  <p className="font-medium text-gray-900">{item.topic}</p>
                  <p className="text-gray-600">
                    {item.product.name} • {item.status} • {new Date(item.createdAt).toLocaleString()}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </div>
      </section>
    </main>
  );
}
