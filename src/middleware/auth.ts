import type { FastifyReply, FastifyRequest } from 'fastify';
import { UserRole } from '@prisma/client';

import { env } from '../config/env';
import { getPrismaClient } from '../db/prisma';
import { verifyAppJwt } from '../routes/auth';

function getBearerToken(request: FastifyRequest): string | null {
  const header = request.headers.authorization;
  if (!header) {
    return null;
  }

  const [scheme, token] = header.split(' ');
  if (scheme !== 'Bearer' || !token) {
    return null;
  }

  return token;
}

function applyDevHeaderAuth(request: FastifyRequest): boolean {
  if (
    env.NODE_ENV === 'production' ||
    process.env.NODE_ENV === 'production' ||
    process.env.ALLOW_DEV_AUTH !== 'true'
  ) {
    return false;
  }

  const testUserId = request.headers['x-test-user-id'];
  if (typeof testUserId === 'string' && testUserId.trim()) {
    request.userId = testUserId.trim();
    request.userEmail = request.headers['x-test-user-email'] as string | undefined;

    const testRole = request.headers['x-test-user-role'];
    if (typeof testRole === 'string' && testRole.trim()) {
      const normalizedRole = testRole.trim().toUpperCase();
      if (normalizedRole in UserRole) {
        request.userRole = normalizedRole as UserRole;
      }
    }
    return true;
  }

  return false;
}

export async function authenticateRequest(request: FastifyRequest, reply: FastifyReply): Promise<void> {
  if (applyDevHeaderAuth(request)) {
    return;
  }

  const token = getBearerToken(request);

  if (!token) {
    await reply.status(401).send({ error: 'Missing Bearer token' });
    return;
  }

  try {
    const user = verifyAppJwt(token);
    const activeUser = await getPrismaClient().user.findUnique({
      where: { id: user.sub },
      select: { deactivatedAt: true }
    });
    if (!activeUser || activeUser.deactivatedAt) {
      await reply.status(401).send({ error: 'Unauthorized' });
      return;
    }
    request.userId = user.sub;
    request.userEmail = user.email;
    if (user.role) {
      request.userRole = user.role;
    }
    if (user.workspaceId) {
      request.workspaceId = user.workspaceId;
    }
  } catch (error) {
    request.log.warn({ err: error }, 'Auth failed');
    await reply.status(401).send({ error: 'Unauthorized' });
  }
}

export async function optionalAuthenticateRequest(request: FastifyRequest): Promise<void> {
  if (applyDevHeaderAuth(request)) {
    return;
  }

  const token = getBearerToken(request);

  if (!token) {
    // No token provided - allow unauthenticated access
    return;
  }

  try {
    const user = verifyAppJwt(token);
    const activeUser = await getPrismaClient().user.findUnique({
      where: { id: user.sub },
      select: { deactivatedAt: true }
    });
    if (!activeUser || activeUser.deactivatedAt) {
      request.log.warn({ userId: user.sub }, 'Optional auth rejected for inactive account');
      return;
    }
    request.userId = user.sub;
    request.userEmail = user.email;
    if (user.role) {
      request.userRole = user.role;
    }
    if (user.workspaceId) {
      request.workspaceId = user.workspaceId;
    }
  } catch (error) {
    request.log.warn({ err: error }, 'Optional auth failed, continuing as unauthenticated');
    // Don't fail on auth error for optional auth
  }
}
