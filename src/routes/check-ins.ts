import { DailyParticipationStatus, Prisma } from '@prisma/client';
import type { FastifyInstance } from 'fastify';

import { authenticateRequest } from '../middleware/auth';
import { getPrismaClient } from '../db/prisma';

type DailyMood = 'HAPPY' | 'ENERGETIC' | 'NEUTRAL' | 'STRESSED' | 'TIRED' | 'LOW';
const moods = new Set<string>(['HAPPY', 'ENERGETIC', 'NEUTRAL', 'STRESSED', 'TIRED', 'LOW']);
const consistencyStatuses = new Set<string>(Object.values(DailyParticipationStatus));
const habitKeys = ['physicalActivity', 'healthyEating', 'sleepQuality', 'mindfulness'] as const;

interface DailyCheckInBody {
  mood: DailyMood;
  waterIntakeMl: number;
  physicalActivity: boolean;
  healthyEating: boolean;
  sleepQuality: boolean;
  mindfulness: boolean;
  consistency: DailyParticipationStatus;
  reflection?: string;
}

function utcDay(date: Date): Date {
  return new Date(Date.UTC(date.getUTCFullYear(), date.getUTCMonth(), date.getUTCDate()));
}

function parseDay(value: unknown): Date | null {
  if (typeof value !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(value)) return null;
  const date = new Date(`${value}T00:00:00.000Z`);
  return Number.isNaN(date.getTime()) || date.toISOString().slice(0, 10) !== value ? null : date;
}

function isValidBody(body: DailyCheckInBody): boolean {
  return Boolean(
    body &&
      moods.has(body.mood) &&
      consistencyStatuses.has(body.consistency) &&
      Number.isInteger(body.waterIntakeMl) &&
      body.waterIntakeMl >= 0 &&
      body.waterIntakeMl <= 20_000 &&
      habitKeys.every((key) => typeof body[key] === 'boolean') &&
      (body.reflection === undefined || (typeof body.reflection === 'string' && body.reflection.length <= 500))
  );
}

export async function checkInRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get('/check-ins', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });

    const today = utcDay(new Date());
    const defaultFrom = new Date(today);
    defaultFrom.setUTCDate(defaultFrom.getUTCDate() - 29);
    const query = request.query as { from?: string; to?: string };
    const from = query.from === undefined ? defaultFrom : parseDay(query.from);
    const to = query.to === undefined ? today : parseDay(query.to);

    if (!from || !to || from > to || (to.getTime() - from.getTime()) / 86_400_000 > 365) {
      return reply.status(400).send({ error: 'from and to must be valid dates within a 366-day range' });
    }

    try {
      const entries = await getPrismaClient().dailyWellnessCheckIn.findMany({
        where: { userId: request.userId, entryDate: { gte: from, lte: to } },
        orderBy: { entryDate: 'desc' }
      });
      const last7Start = new Date(today);
      last7Start.setUTCDate(last7Start.getUTCDate() - 6);
      const last30Start = new Date(today);
      last30Start.setUTCDate(last30Start.getUTCDate() - 29);
      const daysElapsed = (start: Date) => Math.floor((today.getTime() - start.getTime()) / 86_400_000) + 1;
      const consistency = (start: Date) => {
        const activeDays = entries.filter((entry) => entry.entryDate >= start).length;
        return {
          checkIns: activeDays,
          days: daysElapsed(start),
          percentage: Math.round((activeDays / daysElapsed(start)) * 100)
        };
      };

      return reply.status(200).send({
        items: entries.map((entry) => ({
          ...entry,
          mood: entry.mood.toUpperCase(),
          entryDate: entry.entryDate.toISOString().slice(0, 10)
        })),
        today: today.toISOString().slice(0, 10),
        weekly: consistency(last7Start),
        monthly: consistency(last30Start)
      });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to fetch daily check-ins' });
    }
  });

  fastify.post<{ Body: DailyCheckInBody }>('/check-ins', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const body = request.body;

    if (!isValidBody(body)) {
      return reply.status(400).send({ error: 'Provide a valid mood, habits, water intake, consistency, and reflection (max 500 characters).' });
    }

    try {
      const entryDate = utcDay(new Date());
      const reflection = body.reflection?.trim() || null;
      const item = await getPrismaClient().dailyWellnessCheckIn.create({
        data: {
          userId: request.userId,
          checkInDate: entryDate,
          entryDate,
          mood: body.mood,
          habits: {
            waterIntakeMl: body.waterIntakeMl,
            physicalActivity: body.physicalActivity,
            healthyEating: body.healthyEating,
            sleepQuality: body.sleepQuality,
            mindfulness: body.mindfulness
          },
          waterIntakeMl: body.waterIntakeMl,
          physicalActivity: body.physicalActivity,
          healthyEating: body.healthyEating,
          sleepQuality: body.sleepQuality,
          mindfulness: body.mindfulness,
          consistency: body.consistency,
          reflection,
          reflectionText: reflection
        }
      });
      return reply.status(201).send({ item });
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2002') {
        return reply.status(409).send({ error: 'You already completed today’s check-in.' });
      }
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to save daily check-in' });
    }
  });
}