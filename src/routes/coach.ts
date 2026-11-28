import type { FastifyInstance, FastifyRequest, FastifyReply } from 'fastify';
import {
  CoachAssignmentStatus,
  CoachFeedbackStatus,
  DailyParticipationStatus,
  NotificationDeliveryStatus,
  NotificationType,
  UserRole
} from '@prisma/client';
import { getPrismaClient } from '../db/prisma';
import { authenticateRequest } from '../middleware/auth';
import { requireAssignedCoach, requireRole } from '../middleware/rbac';

function getInitials(name: string): string {
  const parts = name.trim().split(/\s+/);
  if (parts.length === 0 || !parts[0]) return 'MB';
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

export async function coachRoutes(fastify: FastifyInstance): Promise<void> {
  // 1. GET /coach/roster
  fastify.get(
    '/coach/roster',
    {
      preHandler: [authenticateRequest, requireRole([UserRole.COACH, UserRole.ADMIN])]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const coachId = request.userId;
      if (!coachId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const prisma = getPrismaClient();

      const assignments = await prisma.coachAssignment.findMany({
        where: {
          coachId,
          status: CoachAssignmentStatus.ACTIVE
        },
        include: {
          member: {
            include: {
              participations: {
                include: {
                  checkIns: {
                    orderBy: { checkInDate: 'desc' }
                  }
                }
              },
              coachFeedbackRequests: {
                where: {
                  status: { in: [CoachFeedbackStatus.REQUESTED, CoachFeedbackStatus.IN_REVIEW] }
                }
              }
            }
          }
        }
      });

      const members = assignments.map((a) => {
        const m = a.member;
        const allCheckIns = m.participations.flatMap((p) => p.checkIns);
        allCheckIns.sort((x, y) => y.checkInDate.getTime() - x.checkInDate.getTime());

        const completedCheckIns = allCheckIns.filter(
          (c) => c.participationStatus === DailyParticipationStatus.COMPLETED
        );

        // Calculate streak
        const uniqueDays = new Set<string>();
        for (const c of completedCheckIns) {
          uniqueDays.add(c.checkInDate.toISOString().slice(0, 10));
        }

        let currentStreak = 0;
        const today = new Date();
        const todayStr = today.toISOString().slice(0, 10);
        const yesterday = new Date(today);
        yesterday.setUTCDate(yesterday.getUTCDate() - 1);
        const yesterdayStr = yesterday.toISOString().slice(0, 10);

        const checkDate = uniqueDays.has(todayStr) ? today : (uniqueDays.has(yesterdayStr) ? yesterday : null);
        if (checkDate) {
          const cursor = new Date(checkDate);
          while (true) {
            const str = cursor.toISOString().slice(0, 10);
            if (uniqueDays.has(str)) {
              currentStreak++;
              cursor.setUTCDate(cursor.getUTCDate() - 1);
            } else {
              break;
            }
          }
        }

        const latestCheckIn = allCheckIns[0];
        const adherenceRate = allCheckIns.length > 0 ? completedCheckIns.length / allCheckIns.length : 1.0;

        return {
          id: m.id,
          name: m.displayName || m.username,
          email: m.email,
          primaryGoal: m.primaryGoal || 'Improve Overall Fitness',
          currentStreak,
          adherenceRate,
          lastCheckInDate: latestCheckIn ? latestCheckIn.checkInDate.toISOString() : null,
          lastCheckInStatus: latestCheckIn ? latestCheckIn.participationStatus : 'NONE',
          pendingFeedbackCount: m.coachFeedbackRequests.length
        };
      });

      return reply.send({
        coachId,
        totalAssigned: members.length,
        members
      });
    }
  );

  // 2. Review Queue Handler (serves both /coach/review-queue and /coach/feedback-queue)
  const handleReviewQueue = async (request: FastifyRequest, reply: FastifyReply) => {
    const coachId = request.userId;
    if (!coachId) {
      return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
    }

    const prisma = getPrismaClient();

    const assignments = await prisma.coachAssignment.findMany({
      where: {
        coachId,
        status: CoachAssignmentStatus.ACTIVE
      },
      include: {
        member: {
          include: {
            participations: {
              include: {
                checkIns: {
                  orderBy: { checkInDate: 'desc' }
                }
              }
            }
          }
        }
      }
    });

    const memberIds = assignments.map((a) => a.memberId);

    const requests = await prisma.coachFeedbackRequest.findMany({
      where: {
        userId: { in: memberIds },
        status: { in: [CoachFeedbackStatus.REQUESTED, CoachFeedbackStatus.IN_REVIEW] }
      },
      include: {
        user: true
      },
      orderBy: { createdAt: 'desc' }
    });

    const requestedMemberIds = new Set(requests.map((r) => r.userId));

    // A. Explicit feedback requests
    const feedbackItems = requests.map((r) => {
      const memberName = r.user.displayName || r.user.username;
      const topicLower = (r.topic || '').toLowerCase();
      const derivedCategory = topicLower.includes('form')
        ? 'FORM_CHECK'
        : topicLower.includes('missed')
        ? 'MISSED_LOGS'
        : 'WEEKLY_CHECKIN';

      return {
        id: r.id,
        memberId: r.userId,
        memberName,
        avatarInitials: getInitials(memberName),
        topic: r.topic,
        context: r.context,
        preferredOutcome: r.preferredOutcome,
        category: derivedCategory,
        summary: r.context || r.topic || 'Coaching review requested',
        workoutSummary: r.topic,
        status: r.status === CoachFeedbackStatus.REQUESTED ? 'PENDING' : r.status,
        submittedAt: r.createdAt.toISOString(),
        createdAt: r.createdAt.toISOString()
      };
    });

    // B. Inactivity & At-Risk Alerts (SYSTEM_FLOWS.md Step 3 & 5: Prioritized by inactivity risk)
    const inactivityItems: typeof feedbackItems = [];
    const today = new Date();
    const todayStr = today.toISOString().slice(0, 10);
    const yesterday = new Date(today);
    yesterday.setUTCDate(yesterday.getUTCDate() - 1);
    const yesterdayStr = yesterday.toISOString().slice(0, 10);

    for (const a of assignments) {
      if (requestedMemberIds.has(a.memberId)) continue;

      const m = a.member;
      const allCheckIns = m.participations.flatMap((p) => p.checkIns);
      allCheckIns.sort((x, y) => y.checkInDate.getTime() - x.checkInDate.getTime());

      const latestCheckIn = allCheckIns[0];
      const completedCount = allCheckIns.filter(
        (c) => c.participationStatus === DailyParticipationStatus.COMPLETED
      ).length;
      const adherence = allCheckIns.length > 0 ? completedCount / allCheckIns.length : 1.0;

      const lastCheckInDateStr = latestCheckIn ? latestCheckIn.checkInDate.toISOString().slice(0, 10) : null;
      const missedRecently = !lastCheckInDateStr || (lastCheckInDateStr !== todayStr && lastCheckInDateStr !== yesterdayStr);
      const isSkipped = latestCheckIn?.participationStatus === DailyParticipationStatus.SKIPPED;

      if ((missedRecently || isSkipped || adherence < 0.7) && allCheckIns.length > 0) {
        const memberName = m.displayName || m.username;
        inactivityItems.push({
          id: `inactivity-risk-${m.id}`,
          memberId: m.id,
          memberName,
          avatarInitials: getInitials(memberName),
          topic: isSkipped ? 'Skipped Check-in' : 'Missed Recent Check-in',
          context: `Adherence rate at ${Math.round(adherence * 100)}%. Last recorded status: ${latestCheckIn?.participationStatus || 'NONE'}.`,
          preferredOutcome: 'Re-engage member and adjust difficulty/protocol if needed.',
          category: 'MISSED_LOGS',
          summary: `Inactivity Alert: ${memberName} (${Math.round(adherence * 100)}% adherence)`,
          workoutSummary: `Last active: ${lastCheckInDateStr || 'No recent check-in'}`,
          status: 'PENDING',
          submittedAt: latestCheckIn ? latestCheckIn.checkInDate.toISOString() : new Date().toISOString(),
          createdAt: latestCheckIn ? latestCheckIn.checkInDate.toISOString() : new Date().toISOString()
        });
      }
    }

    const queue = [...feedbackItems, ...inactivityItems];

    return reply.send({
      total: queue.length,
      queue
    });
  };

  // 2a. GET /coach/review-queue (Docs standard: FEATURES.md COCH-02, SRD.md 5.5, SYSTEM_FLOWS.md Step 2)
  fastify.get(
    '/coach/review-queue',
    {
      preHandler: [authenticateRequest, requireRole([UserRole.COACH, UserRole.ADMIN])]
    },
    handleReviewQueue
  );

  // 2b. GET /coach/feedback-queue (Web & Mobile backward-compatibility alias)
  fastify.get(
    '/coach/feedback-queue',
    {
      preHandler: [authenticateRequest, requireRole([UserRole.COACH, UserRole.ADMIN])]
    },
    handleReviewQueue
  );

  // 3. POST /coach/feedback
  fastify.post(
    '/coach/feedback',
    {
      preHandler: [authenticateRequest, requireRole([UserRole.COACH, UserRole.ADMIN])]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const coachId = request.userId;
      if (!coachId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const body = request.body as any;
      const prisma = getPrismaClient();

      if (!body?.feedbackRequestId && !body?.memberId) {
        return reply.status(400).send({
          error: 'feedbackRequestId or memberId is required',
          message: 'Must provide either feedbackRequestId or memberId'
        });
      }

      if (body?.reply !== undefined && typeof body.reply === 'string' && !body.reply.trim()) {
        return reply.status(400).send({
          error: 'reply cannot be empty or whitespace only',
          message: 'reply cannot be empty or whitespace only'
        });
      }

      if (body?.feedbackText !== undefined && typeof body.feedbackText === 'string' && !body.feedbackText.trim()) {
        return reply.status(400).send({
          error: 'feedbackText cannot be empty or whitespace only',
          message: 'feedbackText cannot be empty or whitespace only'
        });
      }

      // Fetch coach profile for notification attribution
      const coachUser = await prisma.user.findUnique({
        where: { id: coachId },
        select: { displayName: true, username: true }
      });
      const coachName = coachUser?.displayName || coachUser?.username || 'Your Coach';

      // Helper to dispatch in-app notification to member (SYSTEM_FLOWS.md Step 9 & 10)
      const dispatchCoachFeedbackNotification = async (targetMemberId: string, messageText: string): Promise<boolean> => {
        try {
          await prisma.notificationDispatchLog.create({
            data: {
              userId: targetMemberId,
              type: NotificationType.DAILY_CHECK_IN_REMINDER,
              status: NotificationDeliveryStatus.SENT,
              channel: 'IN_APP',
              scheduledAtUtc: new Date(),
              dispatchedAtUtc: new Date(),
              dedupeKey: `coach-feedback-${coachId}-${targetMemberId}-${Date.now()}`,
              payload: {
                type: 'COACH_FEEDBACK',
                title: `Coach ${coachName} left you feedback!`,
                message: messageText,
                coachId,
                coachName,
                category: body?.category || 'Coaching',
                calorieAdjustmentKcal: body?.calorieAdjustmentKcal || 0,
                dispatchedAt: new Date().toISOString()
              },
              reason: `Feedback delivered from Coach ${coachName}`
            }
          });
          return true;
        } catch (notifErr) {
          fastify.log.warn({ err: notifErr }, 'Could not record notification dispatch log');
          return false;
        }
      };

      const applyCalorieAdjustment = async (targetMemberId: string): Promise<void> => {
        if (
          typeof body?.calorieAdjustmentKcal === 'number' &&
          Number.isFinite(body.calorieAdjustmentKcal) &&
          body.calorieAdjustmentKcal !== 0
        ) {
          const goal = await prisma.userNutritionGoal.findUnique({
            where: { userId: targetMemberId }
          });
          const baseCalories = goal?.dailyCalorieTarget ?? 2000;
          const nextTarget = Math.max(1000, Math.min(6000, Math.round(baseCalories + body.calorieAdjustmentKcal)));
          await prisma.userNutritionGoal.upsert({
            where: { userId: targetMemberId },
            create: {
              userId: targetMemberId,
              dailyCalorieTarget: nextTarget
            },
            update: {
              dailyCalorieTarget: nextTarget
            }
          });
        }
      };

      const rawFeedbackRequestId =
        typeof body?.feedbackRequestId === 'string' ? body.feedbackRequestId.trim() : '';
      const isInactivityAlertId = rawFeedbackRequestId.startsWith('inactivity-risk-');
      const resolvedMemberId = isInactivityAlertId
        ? rawFeedbackRequestId.slice('inactivity-risk-'.length).trim()
        : typeof body?.memberId === 'string'
          ? body.memberId.trim()
          : '';

      if (rawFeedbackRequestId && !isInactivityAlertId) {
        const req = await prisma.coachFeedbackRequest.findUnique({
          where: { id: rawFeedbackRequestId }
        });

        if (!req) {
          return reply.status(404).send({ error: 'Not Found', message: 'Feedback request not found' });
        }

        if (request.userRole !== UserRole.ADMIN) {
          const assignment = await prisma.coachAssignment.findFirst({
            where: {
              coachId,
              memberId: req.userId,
              status: CoachAssignmentStatus.ACTIVE
            }
          });
          if (!assignment) {
            return reply.status(403).send({ error: 'Forbidden', message: 'Member not assigned to this coach' });
          }
        }

        const replyContent = body.reply || body.feedbackText || 'Feedback provided';

        const updated = await prisma.coachFeedbackRequest.update({
          where: { id: rawFeedbackRequestId },
          data: {
            status: CoachFeedbackStatus.RESPONDED,
            coachReply: replyContent,
            respondedAt: new Date()
          }
        });

        await applyCalorieAdjustment(req.userId);

        // Dispatch notification (SYSTEM_FLOWS.md Step 9 & 10)
        const notificationDispatched = await dispatchCoachFeedbackNotification(req.userId, replyContent);

        return reply.send({
          success: true,
          message: 'Feedback dispatched successfully',
          updatedRequest: updated,
          notificationDispatched
        });
      }

      if (resolvedMemberId) {
        if (request.userRole !== UserRole.ADMIN) {
          const assignment = await prisma.coachAssignment.findFirst({
            where: {
              coachId,
              memberId: resolvedMemberId,
              status: CoachAssignmentStatus.ACTIVE
            }
          });
          if (!assignment) {
            return reply.status(403).send({ error: 'Forbidden', message: 'Member not assigned to this coach' });
          }
        }

        // Direct feedback note or inactivity-risk intervention for member
        await applyCalorieAdjustment(resolvedMemberId);

        const feedbackContent = body.feedbackText || body.reply || 'Feedback provided';
        const notificationDispatched = await dispatchCoachFeedbackNotification(resolvedMemberId, feedbackContent);

        return reply.send({
          success: true,
          message: 'Member feedback saved successfully',
          notificationDispatched
        });
      }

      return reply.status(400).send({
        error: 'Bad Request',
        message: 'Must provide either feedbackRequestId or memberId'
      });
    }
  );

  // 4. GET /coach/metrics
  fastify.get(
    '/coach/metrics',
    {
      preHandler: [authenticateRequest, requireRole([UserRole.COACH, UserRole.ADMIN])]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const coachId = request.userId;
      if (!coachId) {
        return reply.status(401).send({ error: 'Unauthorized', message: 'Authentication required' });
      }

      const prisma = getPrismaClient();

      const assignments = await prisma.coachAssignment.findMany({
        where: {
          coachId,
          status: CoachAssignmentStatus.ACTIVE
        },
        include: {
          member: {
            include: {
              participations: {
                include: {
                  checkIns: true
                }
              },
              coachFeedbackRequests: {
                where: {
                  status: { in: [CoachFeedbackStatus.REQUESTED, CoachFeedbackStatus.IN_REVIEW] }
                }
              }
            }
          }
        }
      });

      const totalClients = assignments.length;
      let totalCompleted = 0;
      let totalAll = 0;
      let pendingReviews = 0;
      let activeClients = 0;
      let newClientsThisWeek = 0;
      let aiRiskAlerts = 0;

      const now = new Date();
      const sevenDaysAgo = new Date(now.getTime() - 7 * 24 * 60 * 60 * 1000);
      const todayStr = now.toISOString().slice(0, 10);
      const yesterday = new Date(now);
      yesterday.setUTCDate(yesterday.getUTCDate() - 1);
      const yesterdayStr = yesterday.toISOString().slice(0, 10);

      for (const a of assignments) {
        if (a.assignedAt && a.assignedAt >= sevenDaysAgo) {
          newClientsThisWeek += 1;
        }

        const memberPendingCount = a.member.coachFeedbackRequests.length;
        pendingReviews += memberPendingCount;

        const allCheckIns = a.member.participations.flatMap((p) => p.checkIns);
        allCheckIns.sort((x, y) => y.checkInDate.getTime() - x.checkInDate.getTime());

        const completedCount = allCheckIns.filter(
          (c) => c.participationStatus === DailyParticipationStatus.COMPLETED
        ).length;
        totalAll += allCheckIns.length;
        totalCompleted += completedCount;

        const hasRecentCheckIn = allCheckIns.some((c) => c.checkInDate >= sevenDaysAgo);
        if (hasRecentCheckIn) {
          activeClients += 1;
        }

        if (memberPendingCount === 0 && allCheckIns.length > 0) {
          const latestCheckIn = allCheckIns[0];
          const adherence = completedCount / allCheckIns.length;
          const lastCheckInDateStr = latestCheckIn.checkInDate.toISOString().slice(0, 10);
          const missedRecently = lastCheckInDateStr !== todayStr && lastCheckInDateStr !== yesterdayStr;
          const isSkipped = latestCheckIn.participationStatus === DailyParticipationStatus.SKIPPED;

          if (missedRecently || isSkipped || adherence < 0.7) {
            aiRiskAlerts += 1;
          }
        }
      }

      const adherenceRate = totalAll > 0 ? totalCompleted / totalAll : 1.0;

      return reply.send({
        totalClients,
        activeClients,
        adherenceRate,
        pendingReviews,
        newClientsThisWeek,
        aiRiskAlerts
      });
    }
  );

  // 5. GET /coach/members/:id/reports
  fastify.get(
    '/coach/members/:id/reports',
    {
      preHandler: [authenticateRequest, requireAssignedCoach('id')]
    },
    async (request: FastifyRequest, reply: FastifyReply) => {
      const params = request.params as { id: string };
      const memberId = params.id;

      const prisma = getPrismaClient();

      const member = await prisma.user.findUnique({
        where: { id: memberId },
        include: {
          nutritionGoal: true
        }
      });

      if (!member) {
        return reply.status(404).send({ error: 'Not Found', message: 'Member not found' });
      }

      // Health records
      const healthRecords = await prisma.healthRecord.findMany({
        where: { userId: memberId },
        orderBy: { startTime: 'desc' }
      });

      // Workout history
      const workouts = healthRecords.filter((h) => h.type === 'WORKOUT');
      const workoutHistory = workouts.map((w) => ({
        id: w.id,
        durationMinutes: typeof w.value === 'number' ? w.value : (w.metadata as any)?.totalDurationMinutes || (w.value ? Number(w.value) : 45),
        startTime: w.startTime.toISOString(),
        endTime: w.endTime ? w.endTime.toISOString() : null,
        metadata: w.metadata
      }));

      // Nutrition overview
      const nutritionEntries = await prisma.nutritionEntry.findMany({
        where: { userId: memberId },
        orderBy: { consumedAt: 'desc' }
      });

      const nutritionOverview = nutritionEntries.map((n) => ({
        id: n.id,
        totalCalories: n.totalCalories ? Number(n.totalCalories) : 0,
        totalProteinG: n.totalProteinG ? Number(n.totalProteinG) : 0,
        totalCarbsG: n.totalCarbsG ? Number(n.totalCarbsG) : 0,
        totalFatG: n.totalFatG ? Number(n.totalFatG) : 0,
        consumedAt: n.consumedAt.toISOString(),
        rawText: n.rawText
      }));

      // Check-in history
      const participations = await prisma.challengeParticipation.findMany({
        where: { userId: memberId },
        include: {
          checkIns: {
            orderBy: { checkInDate: 'desc' }
          }
        }
      });

      const checkInHistory = participations.flatMap((p) => p.checkIns);
      checkInHistory.sort((a, b) => b.checkInDate.getTime() - a.checkInDate.getTime());

      const completedCheckIns = checkInHistory.filter(
        (c) => c.participationStatus === DailyParticipationStatus.COMPLETED
      );

      // Streak
      const uniqueDays = new Set<string>();
      for (const c of completedCheckIns) {
        uniqueDays.add(c.checkInDate.toISOString().slice(0, 10));
      }

      let streakDays = 0;
      const today = new Date();
      const todayStr = today.toISOString().slice(0, 10);
      const yesterday = new Date(today);
      yesterday.setUTCDate(yesterday.getUTCDate() - 1);
      const yesterdayStr = yesterday.toISOString().slice(0, 10);

      const checkDate = uniqueDays.has(todayStr) ? today : (uniqueDays.has(yesterdayStr) ? yesterday : null);
      if (checkDate) {
        const cursor = new Date(checkDate);
        while (true) {
          const str = cursor.toISOString().slice(0, 10);
          if (uniqueDays.has(str)) {
            streakDays++;
            cursor.setUTCDate(cursor.getUTCDate() - 1);
          } else {
            break;
          }
        }
      }

      const adherenceRate = checkInHistory.length > 0 ? completedCheckIns.length / checkInHistory.length : 1.0;

      return reply.send({
        member: {
          id: member.id,
          name: member.displayName || member.username,
          email: member.email,
          primaryGoal: member.primaryGoal || 'Improve Overall Fitness'
        },
        healthRecords,
        workoutHistory,
        nutritionOverview,
        checkInHistory,
        engagementSummary: {
          streakDays,
          totalCheckIns: completedCheckIns.length,
          adherenceRate
        }
      });
    }
  );
}
