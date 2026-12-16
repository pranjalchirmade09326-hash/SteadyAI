import type { FastifyInstance } from 'fastify';

import { getPrismaClient } from '../db/prisma';
import { authenticateRequest } from '../middleware/auth';
import {
  getWorkoutHistorySummary,
  getWorkoutPreferences,
  logWorkoutSessionSummary
} from '../services/workout-session.service';

interface WorkoutSessionSummaryBody {
  userId?: string;
  sessionId: string;
  startedAt?: string;
  completedAt?: string;
  totalDurationMinutes: number;
  completedExercises: number;
  totalExercises: number;
  workoutPlan?: Record<string, unknown>;
  feedback?: 'TOO_EASY' | 'JUST_RIGHT' | 'TOO_HARD';
  rpeRating?: number | string;
  sourceApp?: string;
  deviceInstallId?: string;
}

interface PostWorkoutBody {
  userId?: string;
  sessionId?: string;
  startedAt?: string;
  completedAt?: string;
  totalDurationMinutes: number;
  completedExercises?: number;
  totalExercises?: number;
  workoutPlan?: Record<string, unknown>;
  feedback?: 'TOO_EASY' | 'JUST_RIGHT' | 'TOO_HARD';
  rpeRating?: number | string;
  sourceApp?: string;
  deviceInstallId?: string;
}

export async function workoutRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get(
    '/workouts/preferences',
    {
      preHandler: [authenticateRequest]
    },
    async (request, reply) => {
      const preferences = await getWorkoutPreferences(request.userId!);
      return preferences;
    }
  );

  fastify.get<{ Querystring: { windowDays?: string } }>(
    '/workouts/history',
    {
      preHandler: [authenticateRequest]
    },
    async (request, reply) => {
      const rawDays = Number(request.query?.windowDays ?? 30);
      const windowDays = Number.isFinite(rawDays) ? Math.max(1, Math.min(90, Math.floor(rawDays))) : 30;
      const history = await getWorkoutHistorySummary(request.userId!, windowDays);
      return history;
    }
  );

  fastify.get(
    '/workouts/today',
    {
      preHandler: [authenticateRequest]
    },
    async (request, reply) => {
      const userId = request.userId!;
      const prisma = getPrismaClient();
      const todayStart = new Date();
      todayStart.setUTCHours(0, 0, 0, 0);

      const rawWorkouts = await prisma.healthRecord.findMany({
        where: {
          userId,
          type: 'WORKOUT',
          startTime: { gte: todayStart },
          NOT: { externalRecordId: 'workout-preferences' }
        },
        orderBy: { startTime: 'desc' }
      });

      const workoutRows = rawWorkouts.filter((w) => {
        const meta = w.metadata && typeof w.metadata === 'object' ? (w.metadata as Record<string, unknown>) : null;
        return w.externalRecordId !== 'workout-preferences' && meta?.metric !== 'workout_preferences';
      });

      const workouts = workoutRows.map((w) => {
        const meta = (w.metadata && typeof w.metadata === 'object' ? w.metadata : {}) as Record<string, unknown>;
        const plan = meta.workoutPlan && typeof meta.workoutPlan === 'object' ? (meta.workoutPlan as Record<string, unknown>) : null;
        const durationMinutes =
          typeof meta.totalDurationMinutes === 'number'
            ? meta.totalDurationMinutes
            : w.value !== null && w.value !== undefined
              ? Number(w.value)
              : 0;

        return {
          id: w.id,
          sessionId: w.externalRecordId.replace(/^workout-session:/, ''),
          title:
            typeof plan?.title === 'string'
              ? plan.title
              : typeof meta.name === 'string'
                ? meta.name
                : 'Workout Session',
          durationMinutes,
          completedExercises: typeof meta.completedExercises === 'number' ? meta.completedExercises : 0,
          totalExercises: typeof meta.totalExercises === 'number' ? meta.totalExercises : 0,
          feedback: meta.feedback ?? null,
          rpeRating: meta.rpeRating ?? null,
          startedAt: w.startTime.toISOString(),
          completedAt: w.endTime ? w.endTime.toISOString() : null
        };
      });

      const totalMinutes = workouts.reduce((sum, w) => sum + w.durationMinutes, 0);

      return reply.send({
        workouts,
        totalMinutes
      });
    }
  );

  fastify.post<{ Body: PostWorkoutBody }>(
    '/workouts',
    {
      preHandler: [authenticateRequest]
    },
    async (request, reply) => {
      const userId = request.userId!;
      const body = request.body;

      if (body?.userId && body.userId !== userId) {
        return reply.status(403).send({ error: 'Forbidden', message: 'Cannot log workout for another user' });
      }
      if (typeof body?.totalDurationMinutes !== 'number' || !Number.isFinite(body.totalDurationMinutes) || body.totalDurationMinutes < 0) {
        return reply.status(400).send({ error: 'totalDurationMinutes must be a non-negative number' });
      }

      const completedExercises =
        typeof body.completedExercises === 'number' && Number.isFinite(body.completedExercises)
          ? body.completedExercises
          : 0;
      const totalExercises =
        typeof body.totalExercises === 'number' && Number.isFinite(body.totalExercises)
          ? body.totalExercises
          : completedExercises;
      const sessionId =
        typeof body.sessionId === 'string' && body.sessionId.trim()
          ? body.sessionId.trim()
          : `workout-${Date.now()}`;

      try {
        const result = await logWorkoutSessionSummary({
          userId,
          sessionId,
          startedAt: body.startedAt,
          completedAt: body.completedAt,
          totalDurationMinutes: body.totalDurationMinutes,
          completedExercises,
          totalExercises,
          workoutPlan: body.workoutPlan,
          feedback: body.feedback,
          rpeRating: body.rpeRating,
          sourceApp: body.sourceApp ?? 'steadyai-workout-api',
          deviceInstallId: body.deviceInstallId
        });
        return reply.status(200).send({ success: true, ...result });
      } catch (error) {
        request.log.error(error);
        return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to save workout' });
      }
    }
  );

  fastify.get(
    '/workouts/exercise-media',
    {
      preHandler: [authenticateRequest]
    },
    async (request, reply) => {
      const prisma = getPrismaClient();
      const media = await prisma.exerciseMedia.findMany({
        orderBy: { displayName: 'asc' }
      });
      return media;
    }
  );
  
  fastify.post<{ Body: WorkoutSessionSummaryBody }>(
    '/workouts/session-summary',
    { preHandler: [authenticateRequest] },
    async (request, reply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized' });
      }

      const body = request.body;
      if (!body?.sessionId || typeof body.sessionId !== 'string') {
        return reply.status(400).send({ error: 'sessionId is required' });
      }
      if (typeof body.totalDurationMinutes !== 'number') {
        return reply.status(400).send({ error: 'totalDurationMinutes must be a number' });
      }
      if (typeof body.completedExercises !== 'number' || typeof body.totalExercises !== 'number') {
        return reply.status(400).send({ error: 'completedExercises and totalExercises must be numbers' });
      }

      try {
        const result = await logWorkoutSessionSummary({
          userId,
          sessionId: body.sessionId,
          startedAt: body.startedAt,
          completedAt: body.completedAt,
          totalDurationMinutes: body.totalDurationMinutes,
          completedExercises: body.completedExercises,
          totalExercises: body.totalExercises,
          workoutPlan: body.workoutPlan,
          feedback: body.feedback,
          rpeRating: body.rpeRating,
          sourceApp: body.sourceApp,
          deviceInstallId: body.deviceInstallId
        });
        return reply.status(200).send({ success: true, ...result });
      } catch (error) {
        request.log.error(error);
        return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to save workout summary' });
      }
    }
  );
}
