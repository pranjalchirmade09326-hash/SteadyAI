import type { FastifyInstance } from 'fastify';

import { authRoutes } from './auth';

import { agentRoutes } from './agents';
import { agentOpsRoutes } from './admin/agentops';
import { assistantRoutes } from './assistant';
import { appsMcpRoutes } from './apps-mcp';
import { challengeRoutes } from './challenges';
import { checkInRoutes } from './check-ins';
import { communityRoutes } from './community';
import { educatorRoutes } from './educator';
import { healthRoutes } from './health';
import { mcpRoutes } from './mcp';
import { notificationRoutes } from './notifications';
import { onboardingRoutes } from './onboarding';
import { nutritionRoutes } from './nutrition';
import { reportsRoutes } from './reports';
import { storeRoutes } from './store';
import { workoutRoutes } from './workouts';
import { platformRoutes } from './platform';
import { userApiKeysRoutes } from './user-api-keys';
import { coachRoutes } from './coach';
import { memberRoutes } from './member';
import { userRoutes } from './user';

export async function registerRoutes(fastify: FastifyInstance): Promise<void> {
  await fastify.register(authRoutes);
  await fastify.register(coachRoutes);
  await fastify.register(memberRoutes);
  await fastify.register(agentOpsRoutes);
  await fastify.register(agentRoutes);
  await fastify.register(assistantRoutes);
  await fastify.register(appsMcpRoutes);
  await fastify.register(challengeRoutes);
  await fastify.register(checkInRoutes);
  await fastify.register(communityRoutes);
  await fastify.register(educatorRoutes);
  await fastify.register(healthRoutes);
  await fastify.register(mcpRoutes);
  await fastify.register(notificationRoutes);
  await fastify.register(onboardingRoutes);
  await fastify.register(nutritionRoutes);
  await fastify.register(reportsRoutes);
  await fastify.register(storeRoutes);
  await fastify.register(workoutRoutes);
  await fastify.register(platformRoutes);
  await fastify.register(userApiKeysRoutes);
  await fastify.register(userRoutes);
}
