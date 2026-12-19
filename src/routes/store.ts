import type { FastifyInstance } from 'fastify';
import { PurchaseStatus } from '@prisma/client';
import { randomUUID } from 'node:crypto';

import type { McpUserSummary } from '../mcp/userSummary';
import { getPrismaClient } from '../db/prisma';
import { authenticateRequest } from '../middleware/auth';
import { buildSoftProductRecommendations } from '../services/product-recommendation.service';
import { getStoreProducts, normalizeStoreCategory } from '../services/store-product.service';

export async function storeRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get('/store/products', async (request, reply) => {
    try {
      const products = await getStoreProducts();
      return reply.status(200).send({ items: products });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to fetch products' });
    }
  });

  fastify.get<{ Params: { id: string } }>('/store/products/:id', async (request, reply) => {
    try {
      const product = await getPrismaClient().product.findFirst({
        where: { id: request.params.id, isActive: true },
        select: {
          id: true, name: true, description: true, priceCents: true, currency: true, category: true,
          imageUrl: true, imageGallery: true, rating: true, reviewCount: true, benefits: true,
          materials: true, isFeatured: true, isNewArrival: true
        }
      });
      if (!product) return reply.status(404).send({ error: 'Product not found' });
      return reply.status(200).send({ ...product, category: normalizeStoreCategory(product.category) });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to fetch product details' });
    }
  });

  fastify.get('/store/cart', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      const items = await getPrismaClient().storeCartItem.findMany({
        where: { userId: request.userId, product: { isActive: true } },
        include: { product: true },
        orderBy: { createdAt: 'asc' }
      });
      const subtotalCents = items.reduce((total, item) => total + item.product.priceCents * item.quantity, 0);
      return reply.status(200).send({ items, subtotalCents, totalCents: subtotalCents });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to load your cart' });
    }
  });

  fastify.post<{ Body: { productId: string; quantity?: number } }>('/store/cart', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const productId = request.body?.productId;
    const quantity = request.body?.quantity ?? 1;
    if (typeof productId !== 'string') return reply.status(400).send({ error: 'productId is required' });
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 20) return reply.status(400).send({ error: 'quantity must be a whole number between 1 and 20' });
    try {
      const prisma = getPrismaClient();
      const product = await prisma.product.findFirst({ where: { id: productId, isActive: true }, select: { id: true } });
      if (!product) return reply.status(404).send({ error: 'Product not found' });
      const key = { userId_productId: { userId: request.userId, productId } };
      const existing = await prisma.storeCartItem.findUnique({ where: key, select: { quantity: true } });
      if (existing && existing.quantity + quantity > 20) return reply.status(400).send({ error: 'A maximum of 20 units per product can be added.' });
      const item = await prisma.storeCartItem.upsert({
        where: key,
        create: { userId: request.userId, productId, quantity },
        update: { quantity: { increment: quantity } },
        include: { product: true }
      });
      return reply.status(200).send({ item });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to add product to cart' });
    }
  });

  fastify.patch<{ Params: { productId: string }; Body: { quantity: number } }>('/store/cart/:productId', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const { quantity } = request.body ?? {};
    if (!Number.isInteger(quantity) || quantity < 1 || quantity > 20) return reply.status(400).send({ error: 'quantity must be a whole number between 1 and 20' });
    try {
      const result = await getPrismaClient().storeCartItem.updateMany({
        where: { userId: request.userId, productId: request.params.productId },
        data: { quantity }
      });
      if (!result.count) return reply.status(404).send({ error: 'Cart item not found' });
      return reply.status(200).send({ message: 'Cart quantity updated.' });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to update cart quantity' });
    }
  });

  fastify.delete<{ Params: { productId: string } }>('/store/cart/:productId', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      await getPrismaClient().storeCartItem.deleteMany({ where: { userId: request.userId, productId: request.params.productId } });
      return reply.status(204).send();
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to remove product from cart' });
    }
  });

  fastify.get('/store/wishlist', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      const items = await getPrismaClient().wishlistItem.findMany({
        where: { userId: request.userId },
        include: { product: { select: { id: true, name: true, imageUrl: true, priceCents: true, currency: true } } },
        orderBy: { createdAt: 'desc' }
      });
      return reply.status(200).send({ items });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to load your wishlist' });
    }
  });

  fastify.post<{ Body: { productId: string } }>('/store/wishlist', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const productId = request.body?.productId;
    if (typeof productId !== 'string' || !/^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(productId)) {
      return reply.status(400).send({ error: 'A valid productId is required.' });
    }
    try {
      const prisma = getPrismaClient();
      const product = await prisma.product.findFirst({ where: { id: productId, isActive: true }, select: { id: true } });
      if (!product) return reply.status(404).send({ error: 'Product not found' });
      const item = await prisma.wishlistItem.upsert({
        where: { userId_productId: { userId: request.userId, productId } },
        create: { id: randomUUID(), userId: request.userId, productId },
        update: {},
        select: { id: true, productId: true }
      });
      return reply.status(200).send({ item });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to save product to your wishlist' });
    }
  });

  fastify.delete<{ Params: { productId: string } }>('/store/wishlist/:productId', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      await getPrismaClient().wishlistItem.deleteMany({
        where: { userId: request.userId, productId: request.params.productId }
      });
      return reply.status(204).send();
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to remove product from your wishlist' });
    }
  });

  fastify.get('/store/orders/my', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      const prisma = getPrismaClient();
      const [purchases, legacyOrders] = await Promise.all([
        prisma.purchase.findMany({
          where: { buyerId: request.userId },
          include: { product: { select: { id: true, name: true, imageUrl: true, currency: true } } },
          orderBy: { createdAt: 'desc' },
          take: 100
        }),
        prisma.storeOrder.findMany({
          where: { userId: request.userId },
          include: { items: true },
          orderBy: { createdAt: 'desc' },
          take: 100
        })
      ]);
      const orderMap = new Map<string, { orderId: string; createdAt: Date; status: string; totalCents: number; items: typeof purchases }>();
      for (const purchase of purchases) {
        const order = orderMap.get(purchase.orderId) ?? {
          orderId: purchase.orderId, createdAt: purchase.createdAt, status: purchase.status,
          totalCents: 0, items: []
        };
        order.totalCents += purchase.totalCents;
        order.items.push(purchase);
        orderMap.set(purchase.orderId, order);
      }
      const purchaseOrders = [...orderMap.values()];
      const existingOrders = legacyOrders.map((order) => ({
        orderId: order.id,
        createdAt: order.createdAt,
        status: order.status,
        totalCents: order.totalCents,
        items: order.items.map((item) => ({
          id: item.id,
          quantity: item.quantity,
          totalCents: item.totalCents,
          product: {
            id: item.productId,
            name: item.productName,
            imageUrl: item.productImageUrl,
            currency: order.currency
          }
        }))
      }));
      return reply.status(200).send({
        items: [...purchaseOrders, ...existingOrders].sort((a, b) => b.createdAt.getTime() - a.createdAt.getTime())
      });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to load order history' });
    }
  });

  fastify.post<{
    Body: {
      customerName: string;
      customerEmail: string;
      deliveryAddress: string;
      deliveryCity: string;
      deliveryPostalCode: string;
      deliveryCountry: string;
    };
  }>('/store/checkout', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const body = request.body ?? {};
    const fields = ['customerName', 'customerEmail', 'deliveryAddress', 'deliveryCity', 'deliveryPostalCode', 'deliveryCountry'] as const;
    if (fields.some((key) => typeof body[key] !== 'string' || !body[key].trim() || body[key].trim().length > 160)) {
      return reply.status(400).send({ error: 'Complete each delivery field using 1 to 160 characters.' });
    }
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(body.customerEmail.trim())) {
      return reply.status(400).send({ error: 'Enter a valid email address.' });
    }

    try {
      const prisma = getPrismaClient();
      const orderId = randomUUID();
      const order = await prisma.$transaction(async (tx) => {
        const cart = await tx.storeCartItem.findMany({
          where: { userId: request.userId, product: { isActive: true } },
          include: { product: { select: { id: true, priceCents: true } } }
        });
        if (!cart.length) return null;
        const totalCents = cart.reduce((total, item) => total + item.product.priceCents * item.quantity, 0);
        if (!Number.isSafeInteger(totalCents) || totalCents <= 0) throw new Error('Cart total is not valid.');
        await tx.purchase.createMany({
          data: cart.map((item) => ({
            orderId,
            buyerId: request.userId!,
            productId: item.product.id,
            quantity: item.quantity,
            totalCents: item.product.priceCents * item.quantity,
            status: PurchaseStatus.PENDING,
            customerName: body.customerName.trim(),
            customerEmail: body.customerEmail.trim().toLowerCase(),
            deliveryAddress: body.deliveryAddress.trim(),
            deliveryCity: body.deliveryCity.trim(),
            deliveryPostalCode: body.deliveryPostalCode.trim(),
            deliveryCountry: body.deliveryCountry.trim()
          }))
        });
        await tx.storeCartItem.deleteMany({ where: { userId: request.userId } });
        const items = await tx.purchase.findMany({
          where: { orderId, buyerId: request.userId },
          include: { product: { select: { id: true, name: true, imageUrl: true, currency: true } } }
        });
        return { orderId, totalCents, items };
      });
      if (!order) return reply.status(409).send({ error: 'Your cart is empty.' });
      return reply.status(201).send({
        ...order,
        demoCheckout: true,
        paymentStatus: 'NOT_PROCESSED',
        message: 'Demo order confirmed. No payment was collected.'
      });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: error instanceof Error ? error.message : 'Failed to create demo order' });
    }
  });

  fastify.post<{ Body: McpUserSummary }>(
    '/store/recommendations',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      const summary = request.body;

      if (!summary || typeof summary !== 'object') {
        return reply.status(400).send({ error: 'MCP user summary is required' });
      }

      if (!summary.profile || typeof summary.profile !== 'object' || typeof summary.userId !== 'string') {
        return reply.status(400).send({ error: 'Invalid MCP user summary payload' });
      }

      try {
        const recommendations = await buildSoftProductRecommendations(summary);
        return reply.status(200).send(recommendations);
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({ error: 'Failed to build product suggestions' });
      }
    }
  );

  fastify.get(
    '/store/coach-feedback/my',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized' });
      }

      try {
        const prisma = getPrismaClient();
        const requests = await prisma.coachFeedbackRequest.findMany({
          where: { userId },
          include: {
            product: {
              select: {
                id: true,
                name: true
              }
            }
          },
          orderBy: { createdAt: 'desc' },
          take: 20
        });
        return reply.status(200).send({ items: requests });
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({ error: 'Failed to fetch coach feedback requests' });
      }
    }
  );

  fastify.post<{
    Body: {
      productId: string;
      topic: string;
      context?: string;
      preferredOutcome?: string;
    };
  }>(
    '/store/coach-feedback',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized' });
      }

      const { productId, topic, context, preferredOutcome } = request.body ?? {};
      if (!productId || typeof productId !== 'string') {
        return reply.status(400).send({ error: 'productId is required' });
      }
      if (!topic || typeof topic !== 'string' || topic.trim().length < 5) {
        return reply.status(400).send({ error: 'topic must be at least 5 characters' });
      }

      try {
        const prisma = getPrismaClient();
        const product = await prisma.product.findFirst({
          where: {
            id: productId,
            isActive: true
          },
          select: {
            id: true,
            name: true,
            priceCents: true
          }
        });

        if (!product) {
          return reply.status(404).send({ error: 'Product not found' });
        }

        const productName = product.name.toLowerCase();
        const isCoachService = productName.includes('coach') || productName.includes('review') || productName.includes('plan');
        if (!isCoachService) {
          return reply.status(400).send({ error: 'Selected product is not a coach feedback service' });
        }

        const result = await prisma.$transaction(async (tx) => {
          const purchase = await tx.purchase.create({
            data: {
              orderId: randomUUID(),
              buyerId: userId,
              productId: product.id,
              quantity: 1,
              totalCents: product.priceCents,
              status: PurchaseStatus.PENDING
            },
            select: { id: true, totalCents: true, purchasedAt: true }
          });

          const feedbackRequest = await tx.coachFeedbackRequest.create({
            data: {
              userId,
              productId: product.id,
              purchaseId: purchase.id,
              topic: topic.trim(),
              context: typeof context === 'string' ? context.trim() || null : null,
              preferredOutcome: typeof preferredOutcome === 'string' ? preferredOutcome.trim() || null : null
            },
            include: {
              product: {
                select: {
                  id: true,
                  name: true
                }
              }
            }
          });

          return { purchase, feedbackRequest };
        });

        return reply.status(201).send({
          message: 'Coach feedback request submitted.',
          request: result.feedbackRequest,
          purchase: result.purchase
        });
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({ error: 'Failed to submit coach feedback request' });
      }
    }
  );
}
