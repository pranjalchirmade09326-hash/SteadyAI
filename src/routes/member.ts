import type { FastifyInstance, FastifyRequest, FastifyReply } from 'fastify';
import { DailyParticipationStatus } from '@prisma/client';
import { getPrismaClient } from '../db/prisma';
import { authenticateRequest } from '../middleware/auth';

export async function memberRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get(
    '/member/dashboard',
    {
      preHandler: [authenticateRequest]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const prisma = getPrismaClient();

      const user = await prisma.user.findUnique({
        where: { id: userId },
        include: {
          nutritionGoal: true
        }
      });

      if (!user) {
        return reply.status(404).send({ error: 'Not Found', message: 'User not found' });
      }

      // 1. Check-ins & Streak
      const participations = await prisma.challengeParticipation.findMany({
        where: { userId },
        include: {
          checkIns: {
            orderBy: { checkInDate: 'desc' }
          }
        }
      });

      const allCheckIns = participations.flatMap((p) => p.checkIns);
      allCheckIns.sort((a, b) => b.checkInDate.getTime() - a.checkInDate.getTime());

      const completedCheckIns = allCheckIns.filter(
        (c) => c.participationStatus === DailyParticipationStatus.COMPLETED
      );
      const totalCheckIns = completedCheckIns.length;

      // Calculate streak: unique days with completed checkIns counting backwards from today or yesterday
      const uniqueDays = new Set<string>();
      for (const c of completedCheckIns) {
        const dayStr = c.checkInDate.toISOString().slice(0, 10);
        uniqueDays.add(dayStr);
      }

      let currentStreakDays = 0;
      const today = new Date();
      const todayStr = today.toISOString().slice(0, 10);

      const yesterday = new Date(today);
      yesterday.setUTCDate(yesterday.getUTCDate() - 1);
      const yesterdayStr = yesterday.toISOString().slice(0, 10);

      let checkDate = uniqueDays.has(todayStr) ? today : (uniqueDays.has(yesterdayStr) ? yesterday : null);

      if (checkDate) {
        const cursor = new Date(checkDate);
        while (true) {
          const str = cursor.toISOString().slice(0, 10);
          if (uniqueDays.has(str)) {
            currentStreakDays++;
            cursor.setUTCDate(cursor.getUTCDate() - 1);
          } else {
            break;
          }
        }
      }

      // Completion rate (ratio 0-1)
      const completionRate =
        allCheckIns.length > 0 ? Number((totalCheckIns / allCheckIns.length).toFixed(4)) : 0;

      // 2. Workouts (exclude workout-preferences config records)
      const rawWorkouts = await prisma.healthRecord.findMany({
        where: {
          userId,
          type: 'WORKOUT',
          NOT: { externalRecordId: 'workout-preferences' }
        },
        orderBy: { startTime: 'desc' },
        take: 20
      });

      const workouts = rawWorkouts
        .filter((w) => {
          const meta =
            w.metadata && typeof w.metadata === 'object' ? (w.metadata as Record<string, unknown>) : null;
          return w.externalRecordId !== 'workout-preferences' && meta?.metric !== 'workout_preferences';
        })
        .slice(0, 10);

      const totalWorkoutMinutes = workouts.reduce((sum, w) => {
        if (w.metadata && typeof (w.metadata as any).totalDurationMinutes === 'number') {
          return sum + (w.metadata as any).totalDurationMinutes;
        }
        return sum + (w.value !== null && w.value !== undefined ? Number(w.value) : 0);
      }, 0);

      // 3. Nutrition (today's totals only; do not count historical days as today)
      const todayStart = new Date();
      todayStart.setUTCHours(0, 0, 0, 0);

      const todayNutrition = await prisma.nutritionEntry.findMany({
        where: {
          userId,
          consumedAt: { gte: todayStart }
        },
        orderBy: { consumedAt: 'desc' }
      });

      const recentNutritionForActivity =
        todayNutrition.length > 0
          ? todayNutrition
          : await prisma.nutritionEntry.findMany({
              where: { userId },
              orderBy: { consumedAt: 'desc' },
              take: 5
            });

      const totalCalories = Math.round(
        todayNutrition.reduce((sum, n) => sum + (n.totalCalories != null ? Number(n.totalCalories) : 0), 0)
      );
      const totalProteinG = Number(
        todayNutrition.reduce((sum, n) => sum + (n.totalProteinG != null ? Number(n.totalProteinG) : 0), 0).toFixed(1)
      );
      const totalCarbsG = Number(
        todayNutrition.reduce((sum, n) => sum + (n.totalCarbsG != null ? Number(n.totalCarbsG) : 0), 0).toFixed(1)
      );
      const totalFatG = Number(
        todayNutrition.reduce((sum, n) => sum + (n.totalFatG != null ? Number(n.totalFatG) : 0), 0).toFixed(1)
      );
      const targetCalories = user.nutritionGoal?.dailyCalorieTarget ?? 2200;
      const targetProteinG =
        user.nutritionGoal?.dailyProteinG != null ? Number(user.nutritionGoal.dailyProteinG) : 160;
      const targetCarbsG =
        user.nutritionGoal?.dailyCarbsG != null ? Number(user.nutritionGoal.dailyCarbsG) : 220;
      const targetFatG =
        user.nutritionGoal?.dailyFatG != null ? Number(user.nutritionGoal.dailyFatG) : 70;
      const targetWaterMl = user.nutritionGoal?.dailyWaterMl ?? 3000;

      // 3b. Water intake today (live from WaterIntakeLog table)
      const todayWaterLogs = await prisma.waterIntakeLog.findMany({
        where: {
          userId,
          loggedAt: { gte: todayStart }
        }
      });
      const currentWaterMl = todayWaterLogs.reduce((sum, w) => sum + w.amountMl, 0);

      // 4. CheckInStatus
      const todayCheckIn = allCheckIns.find((c) => {
        const dStr = c.checkInDate.toISOString().slice(0, 10);
        return dStr === todayStr;
      });

      const latestCheckIn = allCheckIns[0] || null;

      // 5. Daily tasks
      const hasCheckedInToday = Boolean(todayCheckIn && todayCheckIn.participationStatus === DailyParticipationStatus.COMPLETED);
      const hasWorkoutToday = workouts.some((w) => w.startTime.toISOString().slice(0, 10) === todayStr);
      const hasNutritionToday = todayNutrition.length > 0;

      const dailyTasks = [
        {
          id: 'task-checkin',
          title: 'Daily Challenge Check-in',
          completed: hasCheckedInToday
        },
        {
          id: 'task-workout',
          title: 'Daily Workout Session',
          completed: hasWorkoutToday
        },
        {
          id: 'task-nutrition',
          title: 'Log Nutrition & Meals',
          completed: hasNutritionToday
        }
      ];

      // 6. Recent activity
      const recentActivity: Array<{ id: string; type: string; description: string; timestamp: string }> = [];

      for (const c of allCheckIns.slice(0, 3)) {
        recentActivity.push({
          id: `checkin-${c.id}`,
          type: 'CHECK_IN',
          description: `Daily check-in: ${c.participationStatus}`,
          timestamp: c.createdAt.toISOString()
        });
      }

      for (const w of workouts.slice(0, 3)) {
        const metaName = (w.metadata as any)?.name || 'Workout Session';
        const mins =
          typeof (w.metadata as any)?.totalDurationMinutes === 'number'
            ? (w.metadata as any).totalDurationMinutes
            : w.value != null
              ? Number(w.value)
              : 0;
        recentActivity.push({
          id: `workout-${w.id}`,
          type: 'WORKOUT',
          description: `${metaName} (${mins} ${w.unit || 'mins'})`,
          timestamp: w.startTime.toISOString()
        });
      }

      for (const n of recentNutritionForActivity.slice(0, 3)) {
        recentActivity.push({
          id: `nutrition-${n.id}`,
          type: 'NUTRITION',
          description: n.rawText || `Logged meal (${n.totalCalories ?? 0} kcal)`,
          timestamp: n.consumedAt.toISOString()
        });
      }

      // 7. Coach Feedback & In-App Notifications for Member (SYSTEM_FLOWS.md Step 10)
      const recentFeedback = await prisma.coachFeedbackRequest.findMany({
        where: {
          userId,
          status: 'RESPONDED'
        },
        orderBy: { respondedAt: 'desc' },
        take: 3
      });

      const recentNotifications = await prisma.notificationDispatchLog.findMany({
        where: { userId },
        orderBy: { dispatchedAtUtc: 'desc' },
        take: 10
      });

      const coachFeedbackItems: Array<{
        id: string;
        topic: string;
        coachReply: string | null;
        respondedAt: string;
      }> = recentFeedback.map((fb) => ({
        id: fb.id,
        topic: fb.topic,
        coachReply: fb.coachReply,
        respondedAt: fb.respondedAt ? fb.respondedAt.toISOString() : fb.updatedAt.toISOString()
      }));

      for (const fb of recentFeedback) {
        recentActivity.push({
          id: `coach-feedback-${fb.id}`,
          type: 'COACH_FEEDBACK',
          description: `Coach Feedback: ${fb.coachReply || 'Feedback provided'}`,
          timestamp: fb.respondedAt ? fb.respondedAt.toISOString() : fb.updatedAt.toISOString()
        });
      }

      const existingReplies = new Set(
        recentFeedback.map((fb) => (fb.coachReply || '').trim()).filter(Boolean)
      );

      for (const n of recentNotifications) {
        if (!n.payload || typeof n.payload !== 'object') continue;
        const payload = n.payload as Record<string, unknown>;
        if (payload.type !== 'COACH_FEEDBACK') continue;

        const messageText =
          typeof payload.message === 'string' && payload.message.trim()
            ? payload.message.trim()
            : n.reason || 'Feedback provided';

        if (existingReplies.has(messageText)) {
          continue;
        }

        const ts = (n.dispatchedAtUtc || n.createdAt).toISOString();
        coachFeedbackItems.push({
          id: `notif-${n.id}`,
          topic: typeof payload.category === 'string' ? payload.category : 'Coach Feedback',
          coachReply: messageText,
          respondedAt: ts
        });

        recentActivity.push({
          id: `coach-notif-${n.id}`,
          type: 'COACH_FEEDBACK',
          description: `Coach Feedback: ${messageText}`,
          timestamp: ts
        });
      }

      coachFeedbackItems.sort(
        (a, b) => new Date(b.respondedAt).getTime() - new Date(a.respondedAt).getTime()
      );
      recentActivity.sort((a, b) => new Date(b.timestamp).getTime() - new Date(a.timestamp).getTime());

      return reply.send({
        progressSummary: {
          currentStreakDays,
          completionRate,
          totalCheckIns
        },
        dailyTasks,
        recentActivity: recentActivity.slice(0, 6),
        coachFeedback: coachFeedbackItems.slice(0, 5),
        workouts: {
          sessions: workouts.length,
          totalMinutes: totalWorkoutMinutes,
          history: workouts
        },
        nutrition: {
          calories: totalCalories,
          targetCalories,
          proteinG: totalProteinG,
          targetProteinG,
          carbsG: totalCarbsG,
          targetCarbsG,
          fatG: totalFatG,
          targetFatG,
          waterMl: currentWaterMl,
          targetWaterMl,
          entries: todayNutrition.length
        },
        checkInStatus: {
          todayStatus: todayCheckIn ? todayCheckIn.participationStatus : null,
          latestCheckInDate: latestCheckIn ? latestCheckIn.checkInDate.toISOString() : null
        }
      });
    }
  );

  // POST /member/water (Log water intake directly to WaterIntakeLog table)
  fastify.post(
    '/member/water',
    {
      preHandler: [authenticateRequest]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const body = request.body as any;
      const amountMl = typeof body?.amountMl === 'number' && body.amountMl > 0 ? body.amountMl : 250;

      const prisma = getPrismaClient();

      const created = await prisma.waterIntakeLog.create({
        data: {
          userId,
          amountMl,
          loggedAt: new Date()
        }
      });

      const todayStart = new Date();
      todayStart.setUTCHours(0, 0, 0, 0);

      const todayLogs = await prisma.waterIntakeLog.findMany({
        where: {
          userId,
          loggedAt: { gte: todayStart }
        }
      });

      const totalWaterMl = todayLogs.reduce((sum, w) => sum + w.amountMl, 0);

      return reply.status(201).send({
        success: true,
        logged: created,
        amountAddedMl: amountMl,
        totalTodayWaterMl: totalWaterMl
      });
    }
  );

  // GET /member/coach-feedback (Explicit member list of feedback from coach)
  fastify.get(
    '/member/coach-feedback',
    {
      preHandler: [authenticateRequest]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const userId = request.userId;
      if (!userId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const prisma = getPrismaClient();

      const feedbackList = await prisma.coachFeedbackRequest.findMany({
        where: { userId },
        orderBy: { createdAt: 'desc' }
      });

      const notifications = await prisma.notificationDispatchLog.findMany({
        where: { userId },
        orderBy: { dispatchedAtUtc: 'desc' },
        take: 20
      });

      const coachNotifications = notifications.filter(
        (n) => n.payload && typeof n.payload === 'object' && (n.payload as any).type === 'COACH_FEEDBACK'
      );

      return reply.send({
        total: feedbackList.length,
        feedback: feedbackList,
        notifications: coachNotifications
      });
    }
  );
}
