import type { ApiClient } from '@/lib/api';
import type {
  CoachFeedbackListResponse,
  CreateCoachFeedbackRequestInput,
  CreateCoachFeedbackRequestResponse,
  McpUserSummary,
  OptionalProductSuggestionResponse,
  StoreProduct,
  StoreProductsResponse,
  StoreCartResponse,
  StoreCheckoutInput,
  StoreOrder
} from './types';

export async function getStoreProducts(api: ApiClient): Promise<StoreProduct[]> {
  const response = await api.get<StoreProductsResponse>('/api/store/products');
  return Array.isArray(response.items) ? response.items : [];
}

export async function getOptionalProductSuggestions(
  api: ApiClient,
  summary: McpUserSummary
): Promise<OptionalProductSuggestionResponse> {
  return api.post<OptionalProductSuggestionResponse, McpUserSummary>('/api/store/recommendations', {
    body: summary
  });
}

export function listMyCoachFeedbackRequests(api: ApiClient): Promise<CoachFeedbackListResponse> {
  return api.get<CoachFeedbackListResponse>('/api/store/coach-feedback/my');
}

export function createCoachFeedbackRequest(
  api: ApiClient,
  input: CreateCoachFeedbackRequestInput
): Promise<CreateCoachFeedbackRequestResponse> {
  return api.post<CreateCoachFeedbackRequestResponse, CreateCoachFeedbackRequestInput>('/api/store/coach-feedback', {
    body: input
  });
}

export function getStoreCart(api: ApiClient): Promise<StoreCartResponse> {
  return api.get<StoreCartResponse>('/api/store/cart');
}

export function addStoreCartItem(api: ApiClient, productId: string, quantity = 1): Promise<{ item: StoreCartResponse['items'][number] }> {
  return api.post<{ item: StoreCartResponse['items'][number] }, { productId: string; quantity: number }>('/api/store/cart', { body: { productId, quantity } });
}

export function updateStoreCartItem(api: ApiClient, productId: string, quantity: number): Promise<{ message: string }> {
  return api.patch<{ message: string }, { quantity: number }>(`/api/store/cart/${productId}`, { body: { quantity } });
}

export function removeStoreCartItem(api: ApiClient, productId: string): Promise<void> {
  return api.delete<void>(`/api/store/cart/${productId}`);
}

export function getStoreWishlist(api: ApiClient): Promise<{ items: Array<{ productId: string }> }> {
  return api.get<{ items: Array<{ productId: string }> }>('/api/store/wishlist');
}

export function addStoreWishlistItem(api: ApiClient, productId: string): Promise<{ item: { id: string; productId: string } }> {
  return api.post<{ item: { id: string; productId: string } }, { productId: string }>('/api/store/wishlist', { body: { productId } });
}

export function removeStoreWishlistItem(api: ApiClient, productId: string): Promise<void> {
  return api.delete<void>(`/api/store/wishlist/${productId}`);
}

export function checkoutStoreCart(api: ApiClient, input: StoreCheckoutInput): Promise<{
  orderId: string;
  totalCents: number;
  demoCheckout: true;
  paymentStatus: 'NOT_PROCESSED';
  message: string;
}> {
  return api.post('/api/store/checkout', { body: input });
}

export function getStoreOrderHistory(api: ApiClient): Promise<{ items: StoreOrder[] }> {
  return api.get<{ items: StoreOrder[] }>('/api/store/orders/my');
}
