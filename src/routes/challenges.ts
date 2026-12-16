import { DailyParticipationStatus } from '@prisma/client';
import type { FastifyInstance } from 'fastify';

import { authenticateRequest, optionalAuthenticateRequest } from '../middleware/auth';
import { ALLOWED_DAILY_STATUSES, createDailyChallengeCheckIn } from '../services/challenge-checkin.service';
import { enrollUserInChallenge } from '../services/challenge-enrollment.service';
import { generateWeeklyReflection } from '../services/challenge-weekly-reflection.service';
import { getPrismaClient } from '../db/prisma';

interface ChallengeCheckInBody {
  status: DailyParticipationStatus;
  challengeId?: string;
}

interface ChallengeEnrollBody {
  userId?: string;
}

interface WeeklyReflectionBody {
  challengeId?: string;
  weekLabel?: string;
  totalCheckIns: number;
  completedCount: number;
  partialCount: number;
  skippedCount: number;
}

function isUuid(value: string): boolean {
  return /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i.test(value);
}

function challengeCategory(value: string): string {
  const normalized = value.trim().toUpperCase().replace(/[\s-]+/g, '_');
  return ['FITNESS', 'NUTRITION', 'HYDRATION', 'MENTAL_WELLNESS', 'DAILY_CONSISTENCY'].includes(normalized)
    ? normalized
    : 'DAILY_CONSISTENCY';
}

function challengeDifficulty(value: string): string {
  const normalized = value.trim().toUpperCase();
  return ['BEGINNER', 'INTERMEDIATE', 'ADVANCED'].includes(normalized) ? normalized : 'BEGINNER';
}

function serializeChallenge<T extends { category: string; difficulty: string; reward: string | null; rewardBadge: string | null; rewardPoints: number }>(challenge: T) {
  return {
    ...challenge,
    category: challengeCategory(challenge.category),
    difficulty: challengeDifficulty(challenge.difficulty),
    reward: challenge.reward ?? challenge.rewardBadge ?? `${challenge.rewardPoints} points`
  };
}

export async function challengeRoutes(fastify: FastifyInstance): Promise<void> {
  // Get all challenges
  fastify.get(
    '/challenges',
    { preHandler: optionalAuthenticateRequest },
    async (request, reply) => {
      const prisma = getPrismaClient();

      try {
        const challenges = await prisma.challenge.findMany({
          where: {
            status: 'ACTIVE'
          },
          include: {
            group: true,
            creator: {
              select: {
                id: true,
                username: true,
                displayName: true
              }
            },
            participations: request.userId
              ? {
                  where: { userId: request.userId },
                  select: {
                    status: true,
                    createdAt: true,
                    checkIns: {
                      select: { checkInDate: true, participationStatus: true },
                      orderBy: { checkInDate: 'desc' }
                    }
                  }
                }
            : false,
            _count: { select: { participations: true } }
          },
          orderBy: { createdAt: 'desc' }
        });

        return reply.status(200).send(challenges.map(serializeChallenge));
      } catch (error) {
        request.log.error(error);
        return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to fetch challenges' });
      }
    }
  );

  // Get single challenge by ID
  fastify.get<{ Params: { id: string } }>(
    '/challenges/:id',
    { preHandler: optionalAuthenticateRequest },
    async (request, reply) => {
      const prisma = getPrismaClient();
      const { id } = request.params;

      try {
        const challenge = await prisma.challenge.findUnique({
          where: { id },
          include: {
            group: true,
            creator: {
              select: {
                id: true,
                username: true,
                displayName: true
              }
            },
            participations: request.userId
              ? {
                  where: { userId: request.userId },
                  select: {
                    status: true,
                    createdAt: true,
                    checkIns: {
                      select: { checkInDate: true, participationStatus: true },
                      orderBy: { checkInDate: 'desc' }
                    }
                  }
                }
              : false,
            _count: { select: { participations: true } }
          }
        });

        if (!challenge) {
          return reply.status(404).send({ error: 'Challenge not found' });
        }

        return reply.status(200).send(serializeChallenge(challenge));
      } catch (error) {
        request.log.error(error);
        return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to fetch challenge' });
      }
    }
  );

  fastify.post<{ Params: { id: string } }>(
    '/challenges/:id/join',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
      const { id } = request.params;
      if (!isUuid(id)) return reply.status(400).send({ error: 'Invalid challenge id' });

      try {
        const prisma = getPrismaClient();
        const challenge = await prisma.challenge.findFirst({
          where: { id, status: 'ACTIVE' },
          select: { id: true }
        });
        if (!challenge) return reply.status(404).send({ error: 'Active challenge not found' });

        const participation = await prisma.challengeParticipation.upsert({
          where: { challengeId_userId: { challengeId: id, userId: request.userId } },
          create: { challengeId: id, userId: request.userId, status: 'JOINED' },
          update: { status: 'JOINED' }
        });
        return reply.status(200).send({ participation });
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({ error: 'Failed to join challenge' });
      }
    }
  );

  fastify.delete<{ Params: { id: string } }>(
    '/challenges/:id/join',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
      const { id } = request.params;
      if (!isUuid(id)) return reply.status(400).send({ error: 'Invalid challenge id' });

      try {
        await getPrismaClient().challengeParticipation.updateMany({
          where: { challengeId: id, userId: request.userId, status: 'JOINED' },
          data: { status: 'DROPPED' }
        });
        return reply.status(204).send();
      } catch (error) {
        request.log.error(error);
        return reply.status(500).send({ error: 'Failed to leave challenge' });
      }
    }
  );

  fastify.post<{ Body: ChallengeCheckInBody }>(
    '/challenges/check-in',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      const userId = request.userId;
      const { status, challengeId } = request.body ?? {};

      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized' });
      }

      if (!status || !ALLOWED_DAILY_STATUSES.has(status) || (challengeId !== undefined && !isUuid(challengeId))) {
        return reply.status(400).send({ error: 'status must be one of COMPLETED, PARTIAL, SKIPPED' });
      }

      try {
        const summary = await createDailyChallengeCheckIn({
          userId,
          status,
          challengeId
        });

        return reply.status(201).send(summary);
      } catch (error) {
        const message = error instanceof Error ? error.message : 'Failed to save check-in';

        if (message.includes('already submitted')) {
          return reply.status(409).send({ error: message });
        }

        if (message.includes('No active challenge participation')) {
          return reply.status(403).send({ error: message });
        }

        request.log.error(error);
        return reply.status(400).send({ error: message });
      }
    }
  );

  fastify.post<{ Body: ChallengeEnrollBody }>(
    '/challenges/enroll',
    { preHandler: optionalAuthenticateRequest },
    async (request, reply) => {
      const requestedUserId = request.body?.userId;
      const authenticatedUserId = request.userId;
      const finalUserId = requestedUserId ?? authenticatedUserId;

      if (!finalUserId) {
        return reply.status(400).send({ error: 'userId is required' });
      }

      if (requestedUserId && authenticatedUserId && requestedUserId !== authenticatedUserId) {
        return reply.status(403).send({ error: 'userId does not match authenticated user' });
      }

      try {
        const result = await enrollUserInChallenge({ userId: finalUserId });
        return reply.status(201).send(result);
      } catch (error) {
        const message = error instanceof Error ? error.message : 'Failed to enroll user';

        if (message.includes('User not found')) {
          return reply.status(404).send({ error: message });
        }

        request.log.error(error);
        return reply.status(400).send({ error: message });
      }
    }
  );

  fastify.post<{ Body: WeeklyReflectionBody }>(
    '/challenges/weekly-reflection',
    { preHandler: authenticateRequest },
    async (request, reply) => {
      if (!request.userId) {
        return reply.status(401).send({ error: 'Unauthorized' });
      }

      const body = request.body;

      if (
        typeof body?.totalCheckIns !== 'number' ||
        typeof body?.completedCount !== 'number' ||
        typeof body?.partialCount !== 'number' ||
        typeof body?.skippedCount !== 'number'
      ) {
        return reply.status(400).send({
          error: 'totalCheckIns, completedCount, partialCount, and skippedCount must be numbers'
        });
      }

      try {
        const reflection = generateWeeklyReflection({
          challengeId: body.challengeId,
          weekLabel: body.weekLabel,
          totalCheckIns: body.totalCheckIns,
          completedCount: body.completedCount,
          partialCount: body.partialCount,
          skippedCount: body.skippedCount
        });

        return reply.status(200).send(reflection);
      } catch (error) {
        request.log.error(error);
        return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to generate weekly reflection' });
      }
    }
  );
}
