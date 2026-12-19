import { Prisma } from '@prisma/client';
import type { FastifyInstance } from 'fastify';

import { authenticateRequest } from '../middleware/auth';
import { getPrismaClient } from '../db/prisma';
import { hashPassword, verifyPassword } from './auth';

const booleanPreferences = ['dailyCheckInReminder', 'weeklyReflection', 'communityReplies', 'emailNotifications', 'pushNotifications', 'challengeUpdates', 'aiRecommendations'] as const;
const profileTextFields = ['displayName', 'primaryGoal', 'experienceLevel', 'activityLevel', 'timeAvailability'] as const;

interface SettingsBody {
  displayName?: string;
  email?: string;
  age?: number | null;
  avatarUrl?: string | null;
  primaryGoal?: string | null;
  experienceLevel?: string | null;
  activityLevel?: string | null;
  timeAvailability?: string | null;
  dietaryPreferences?: string[];
  wellnessInterests?: string[];
  shareHealthData?: boolean;
  personalizedRecommendations?: boolean;
  notifications?: Partial<Record<(typeof booleanPreferences)[number], boolean>>;
}

function isStringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.length <= 20 && value.every((item) => typeof item === 'string' && item.trim().length <= 50);
}

function validateSettingsBody(body: SettingsBody): string | null {
  if (!body || typeof body !== 'object') return 'Settings payload must be an object.';
  if (body.displayName !== undefined && (typeof body.displayName !== 'string' || body.displayName.trim().length < 1 || body.displayName.trim().length > 80)) return 'Name must be between 1 and 80 characters.';
  if (body.email !== undefined && (typeof body.email !== 'string' || !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(body.email.trim()))) return 'Enter a valid email address.';
  if (body.age !== undefined && body.age !== null && (!Number.isInteger(body.age) || body.age < 13 || body.age > 120)) return 'Age must be between 13 and 120.';
  if (body.avatarUrl !== undefined && body.avatarUrl !== null && (typeof body.avatarUrl !== 'string' || !isHttpsUrl(body.avatarUrl))) return 'Profile photo must be a valid HTTPS image URL.';
  for (const key of profileTextFields) {
    const value = body[key];
    if (value !== undefined && value !== null && (typeof value !== 'string' || value.trim().length > 120)) return `${key} must be 120 characters or fewer.`;
  }
  if (body.dietaryPreferences !== undefined && !isStringList(body.dietaryPreferences)) return 'Dietary preferences must be a list of up to 20 short values.';
  if (body.wellnessInterests !== undefined && !isStringList(body.wellnessInterests)) return 'Wellness interests must be a list of up to 20 short values.';
  if (body.shareHealthData !== undefined && typeof body.shareHealthData !== 'boolean') return 'shareHealthData must be a boolean.';
  if (body.personalizedRecommendations !== undefined && typeof body.personalizedRecommendations !== 'boolean') return 'personalizedRecommendations must be a boolean.';
  if (body.notifications !== undefined) {
    if (!body.notifications || typeof body.notifications !== 'object') return 'notifications must be an object.';
    for (const key of Object.keys(body.notifications)) {
      if (!booleanPreferences.includes(key as (typeof booleanPreferences)[number]) || typeof body.notifications[key as keyof typeof body.notifications] !== 'boolean') return 'Notification preferences must be boolean values.';
    }
  }
  return null;
}

function isHttpsUrl(value: string): boolean {
  try {
    return new URL(value).protocol === 'https:';
  } catch {
    return false;
  }
}

export async function userRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get('/user/settings', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    try {
      const user = await getPrismaClient().user.findUnique({
        where: { id: request.userId },
        select: {
          id: true, email: true, displayName: true, avatarUrl: true, age: true, primaryGoal: true,
          experienceLevel: true, activityLevel: true, timeAvailability: true, dietaryPreferences: true,
          wellnessInterests: true, shareHealthData: true, personalizedRecommendations: true,
          notificationSettings: {
            select: {
              dailyCheckInReminder: true, weeklyReflection: true, communityReplies: true,
              emailNotifications: true, pushNotifications: true, challengeUpdates: true, aiRecommendations: true
            }
          }
        }
      });
      if (!user) return reply.status(404).send({ error: 'User not found' });
      return reply.status(200).send({
        ...user,
        notifications: user.notificationSettings ?? {
          dailyCheckInReminder: false, weeklyReflection: false, communityReplies: false,
          emailNotifications: true, pushNotifications: false, challengeUpdates: true, aiRecommendations: true
        }
      });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to load account settings' });
    }
  });

  fastify.patch<{ Body: SettingsBody }>('/user/settings', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const userId = request.userId;
    const body = request.body;
    const validationError = validateSettingsBody(body);
    if (validationError) return reply.status(400).send({ error: validationError });

    const profile: Prisma.UserUpdateInput = {};
    for (const key of profileTextFields) {
      const value = body[key];
      if (value !== undefined) profile[key] = typeof value === 'string' ? value.trim() || null : value;
    }
    if (body.email !== undefined) profile.email = body.email.trim().toLowerCase();
    if (body.age !== undefined) profile.age = body.age;
    if (body.avatarUrl !== undefined) profile.avatarUrl = body.avatarUrl?.trim() || null;
    if (body.dietaryPreferences !== undefined) profile.dietaryPreferences = body.dietaryPreferences.map((item) => item.trim()).filter(Boolean);
    if (body.wellnessInterests !== undefined) profile.wellnessInterests = body.wellnessInterests.map((item) => item.trim()).filter(Boolean);
    if (body.shareHealthData !== undefined) profile.shareHealthData = body.shareHealthData;
    if (body.personalizedRecommendations !== undefined) profile.personalizedRecommendations = body.personalizedRecommendations;

    try {
      const prisma = getPrismaClient();
      const user = await prisma.$transaction(async (tx) => {
        await tx.user.update({ where: { id: userId }, data: profile });
        if (body.notifications) {
          const notifications = body.notifications;
          await tx.userNotificationSettings.upsert({
            where: { userId },
            create: { userId, ...notifications },
            update: notifications
          });
        }
        return tx.user.findUniqueOrThrow({
          where: { id: userId },
          select: {
            id: true, email: true, displayName: true, avatarUrl: true, age: true, primaryGoal: true,
            experienceLevel: true, activityLevel: true, timeAvailability: true, dietaryPreferences: true,
            wellnessInterests: true, shareHealthData: true, personalizedRecommendations: true,
            notificationSettings: {
              select: {
                dailyCheckInReminder: true, weeklyReflection: true, communityReplies: true,
                emailNotifications: true, pushNotifications: true, challengeUpdates: true, aiRecommendations: true
              }
            }
          }
        });
      });
      return reply.status(200).send({ ...user, notifications: user.notificationSettings });
    } catch (error) {
      if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === 'P2002') {
        return reply.status(409).send({ error: 'That email address is already associated with another account.' });
      }
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to save account settings' });
    }
  });

  fastify.post<{ Body: { currentPassword: string; newPassword: string } }>('/user/password', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    const { currentPassword, newPassword } = request.body ?? {};
    if (typeof currentPassword !== 'string' || typeof newPassword !== 'string' || newPassword.length < 8 || newPassword.length > 128) {
      return reply.status(400).send({ error: 'Enter your current password and a new password of 8 to 128 characters.' });
    }

    try {
      const prisma = getPrismaClient();
      const user = await prisma.user.findUnique({ where: { id: request.userId }, select: { passwordHash: true } });
      if (!user) return reply.status(404).send({ error: 'User not found' });
      if (!user.passwordHash) return reply.status(409).send({ error: 'Password changes are unavailable for this sign-in method.' });
      if (!verifyPassword(currentPassword, user.passwordHash)) return reply.status(400).send({ error: 'Current password is incorrect.' });
      await prisma.user.update({ where: { id: request.userId }, data: { passwordHash: hashPassword(newPassword) } });
      return reply.status(200).send({ message: 'Password updated successfully.' });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to update password' });
    }
  });

  fastify.post<{ Body: { confirmation: string } }>('/user/account/delete', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });
    if (request.body?.confirmation !== 'DELETE MY ACCOUNT') {
      return reply.status(400).send({ error: 'Type DELETE MY ACCOUNT to confirm account deletion.' });
    }

    try {
      const prisma = getPrismaClient();
      const now = new Date();
      await prisma.$transaction(async (tx) => {
        await tx.dailyWellnessCheckIn.deleteMany({ where: { userId: request.userId } });
        await tx.healthRecord.deleteMany({ where: { userId: request.userId } });
        await tx.userHealthConnection.deleteMany({ where: { userId: request.userId } });
        await tx.nutritionEntry.deleteMany({ where: { userId: request.userId } });
        await tx.waterIntakeLog.deleteMany({ where: { userId: request.userId } });
        await tx.userNutritionGoal.deleteMany({ where: { userId: request.userId } });
        await tx.nutritionDailySummary.deleteMany({ where: { userId: request.userId } });
        await tx.nutritionHealthCorrelation.deleteMany({ where: { userId: request.userId } });
        await tx.userApiKeys.deleteMany({ where: { userId: request.userId } });
        await tx.userNotificationSettings.deleteMany({ where: { userId: request.userId } });
        await tx.notificationDispatchLog.deleteMany({ where: { userId: request.userId } });
        await tx.storeCartItem.deleteMany({ where: { userId: request.userId } });
        await tx.wishlistItem.deleteMany({ where: { userId: request.userId } });
        await tx.assistantConversation.deleteMany({ where: { userId: request.userId } });
        await tx.purchase.updateMany({
          where: { buyerId: request.userId },
          data: { customerName: null, customerEmail: null, deliveryAddress: null, deliveryCity: null, deliveryPostalCode: null, deliveryCountry: null }
        });
        await tx.storeOrder.updateMany({
          where: { userId: request.userId },
          data: {
            customerName: 'Deleted account',
            customerEmail: `deleted+${request.userId}@deleted.steadyai.invalid`,
            customerPhone: null,
            shippingAddress: '',
            city: '',
            state: '',
            postalCode: '',
            country: ''
          }
        });
        await tx.user.update({
          where: { id: request.userId },
          data: {
            email: `deleted+${request.userId}@deleted.steadyai.invalid`,
            username: `deleted_${request.userId}`,
            displayName: 'Deleted account',
            avatarUrl: null,
            age: null,
            primaryGoal: null,
            experienceLevel: null,
            activityLevel: null,
            timeAvailability: null,
            dietaryPreferences: [],
            wellnessInterests: [],
            bio: null,
            fitnessGoals: [],
            nutritionPreferences: [],
            appearanceSettings: Prisma.DbNull,
            privacySettings: Prisma.DbNull,
            securitySettings: Prisma.DbNull,
            shareHealthData: false,
            personalizedRecommendations: false,
            passwordHash: null,
            deactivatedAt: now
          }
        });
      });
      return reply.status(200).send({ message: 'Your account has been deleted and personal wellness data removed.' });
    } catch (error) {
      request.log.error(error);
      return reply.status(500).send({ error: 'Failed to delete account. Please try again or contact support.' });
    }
  });
}