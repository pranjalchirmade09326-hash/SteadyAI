-- CreateSchema
CREATE SCHEMA IF NOT EXISTS "public";

-- CreateEnum
CREATE TYPE "ChallengeStatus" AS ENUM ('DRAFT', 'ACTIVE', 'COMPLETED', 'ARCHIVED');

-- CreateEnum
CREATE TYPE "ParticipationStatus" AS ENUM ('JOINED', 'COMPLETED', 'DROPPED');

-- CreateEnum
CREATE TYPE "DailyParticipationStatus" AS ENUM ('COMPLETED', 'PARTIAL', 'SKIPPED');

-- CreateEnum
CREATE TYPE "ReactionType" AS ENUM ('LIKE', 'CELEBRATE', 'SUPPORT');

-- CreateEnum
CREATE TYPE "PostType" AS ENUM ('WIN', 'QUESTION', 'CHECK_IN');

-- CreateEnum
CREATE TYPE "PurchaseStatus" AS ENUM ('PENDING', 'PAID', 'FAILED', 'REFUNDED');

-- CreateEnum
CREATE TYPE "CoachFeedbackStatus" AS ENUM ('REQUESTED', 'IN_REVIEW', 'RESPONDED', 'CLOSED');

-- CreateEnum
CREATE TYPE "CoachAssignmentStatus" AS ENUM ('ACTIVE', 'INACTIVE');

-- CreateEnum
CREATE TYPE "NotificationType" AS ENUM ('DAILY_CHECK_IN_REMINDER', 'WEEKLY_REFLECTION', 'COMMUNITY_REPLIES', 'COACH_FEEDBACK');

-- CreateEnum
CREATE TYPE "NotificationDeliveryStatus" AS ENUM ('SENT', 'SKIPPED', 'FAILED');

-- CreateEnum
CREATE TYPE "HealthProvider" AS ENUM ('HEALTH_CONNECT');

-- CreateEnum
CREATE TYPE "HealthConnectionStatus" AS ENUM ('ACTIVE', 'REVOKED', 'ERROR');

-- CreateEnum
CREATE TYPE "HealthRecordType" AS ENUM ('STEPS', 'HEART_RATE', 'SLEEP_SESSION', 'WORKOUT', 'WEIGHT', 'HEIGHT', 'BLOOD_GLUCOSE', 'ACTIVE_ZONE_MINUTES', 'HRV_RESTING', 'RESTING_HEART_RATE', 'BLOOD_PRESSURE', 'OXYGEN_SATURATION', 'RESPIRATORY_RATE', 'BODY_TEMPERATURE', 'VO2_MAX');

-- CreateEnum
CREATE TYPE "SyncBatchStatus" AS ENUM ('STARTED', 'COMPLETED', 'FAILED');

-- CreateEnum
CREATE TYPE "UserRole" AS ENUM ('MEMBER', 'COACH', 'ADMIN');

-- CreateEnum
CREATE TYPE "NutritionInputType" AS ENUM ('TEXT', 'IMAGE', 'TEXT_AND_IMAGE');

-- CreateEnum
CREATE TYPE "NutritionEntryStatus" AS ENUM ('PENDING', 'PROCESSED', 'FAILED');

-- CreateEnum
CREATE TYPE "MealType" AS ENUM ('BREAKFAST', 'LUNCH', 'DINNER', 'SNACK');

-- CreateEnum
CREATE TYPE "MealTemplateSource" AS ENUM ('CURATED', 'USER_CREATED', 'EXTERNAL');

-- CreateEnum
CREATE TYPE "NutritionMealContext" AS ENUM ('BEFORE_WORKOUT', 'AFTER_WORKOUT', 'REGULAR', 'LATE_NIGHT');

-- CreateEnum
CREATE TYPE "NutritionDataSource" AS ENUM ('AI_TEXT', 'AI_IMAGE', 'MANUAL', 'HEALTH_CONNECT_IMPORT');

-- CreateEnum
CREATE TYPE "ExerciseMediaType" AS ENUM ('GIF', 'MP4', 'IMAGE', 'NONE');

-- CreateEnum
CREATE TYPE "AgentRunStatus" AS ENUM ('RUNNING', 'SUCCESS', 'FAILURE');

-- CreateEnum
CREATE TYPE "AgentEventType" AS ENUM ('TOOL_CALL', 'TOOL_RESPONSE', 'LLM_RESPONSE', 'ERROR', 'INFO');

-- CreateTable
CREATE TABLE "User" (
    "id" UUID NOT NULL,
    "email" TEXT NOT NULL,
    "username" TEXT NOT NULL,
    "displayName" TEXT,
    "primaryGoal" TEXT,
    "experienceLevel" TEXT,
    "dietaryPreferences" TEXT[] DEFAULT ARRAY[]::TEXT[],
    "timeAvailability" TEXT,
    "onboardingCompleted" BOOLEAN NOT NULL DEFAULT false,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    "passwordHash" TEXT,
    "role" "UserRole" NOT NULL DEFAULT 'MEMBER',

    CONSTRAINT "User_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Workspace" (
    "id" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "ownerId" UUID NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Workspace_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WorkspaceMember" (
    "id" TEXT NOT NULL,
    "workspaceId" TEXT NOT NULL,
    "userId" UUID NOT NULL,
    "role" "UserRole" NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "WorkspaceMember_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CoachAssignment" (
    "id" UUID NOT NULL,
    "coachId" UUID NOT NULL,
    "memberId" UUID NOT NULL,
    "workspaceId" TEXT,
    "status" "CoachAssignmentStatus" NOT NULL DEFAULT 'ACTIVE',
    "assignedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "CoachAssignment_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ExerciseMedia" (
    "id" UUID NOT NULL,
    "normalizedName" TEXT NOT NULL,
    "displayName" TEXT NOT NULL,
    "thumbnailLabel" TEXT,
    "mediaUrl" TEXT,
    "mediaType" "ExerciseMediaType" NOT NULL DEFAULT 'NONE',
    "gifUrl" TEXT,
    "videoUrl" TEXT,
    "demoUrl" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "ExerciseMedia_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CommunityGroup" (
    "id" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "description" TEXT,
    "ownerId" UUID NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "CommunityGroup_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Challenge" (
    "id" UUID NOT NULL,
    "groupId" UUID NOT NULL,
    "creatorId" UUID NOT NULL,
    "title" TEXT NOT NULL,
    "description" TEXT,
    "dailyTaskDescription" TEXT,
    "startsAt" TIMESTAMP(3),
    "endsAt" TIMESTAMP(3),
    "status" "ChallengeStatus" NOT NULL DEFAULT 'DRAFT',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Challenge_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ChallengeParticipation" (
    "id" UUID NOT NULL,
    "challengeId" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "status" "ParticipationStatus" NOT NULL DEFAULT 'JOINED',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "ChallengeParticipation_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "ChallengeCheckIn" (
    "id" UUID NOT NULL,
    "challengeId" UUID NOT NULL,
    "participationId" UUID NOT NULL,
    "checkInDate" TIMESTAMP(3) NOT NULL,
    "participationStatus" "DailyParticipationStatus" NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "ChallengeCheckIn_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Post" (
    "id" UUID NOT NULL,
    "authorId" UUID NOT NULL,
    "groupId" UUID NOT NULL,
    "challengeId" UUID,
    "parentPostId" UUID,
    "type" "PostType" NOT NULL,
    "content" TEXT NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Post_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Reaction" (
    "id" UUID NOT NULL,
    "postId" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "type" "ReactionType" NOT NULL DEFAULT 'LIKE',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Reaction_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Product" (
    "id" UUID NOT NULL,
    "creatorId" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "description" TEXT,
    "priceCents" INTEGER NOT NULL,
    "currency" TEXT NOT NULL DEFAULT 'USD',
    "isActive" BOOLEAN NOT NULL DEFAULT true,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Product_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "Purchase" (
    "id" UUID NOT NULL,
    "buyerId" UUID NOT NULL,
    "productId" UUID NOT NULL,
    "quantity" INTEGER NOT NULL DEFAULT 1,
    "totalCents" INTEGER NOT NULL,
    "status" "PurchaseStatus" NOT NULL DEFAULT 'PENDING',
    "purchasedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "Purchase_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "CoachFeedbackRequest" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "productId" UUID NOT NULL,
    "purchaseId" UUID,
    "topic" TEXT NOT NULL,
    "context" TEXT,
    "preferredOutcome" TEXT,
    "status" "CoachFeedbackStatus" NOT NULL DEFAULT 'REQUESTED',
    "coachReply" TEXT,
    "respondedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "CoachFeedbackRequest_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserNotificationSettings" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "dailyCheckInReminder" BOOLEAN NOT NULL DEFAULT false,
    "weeklyReflection" BOOLEAN NOT NULL DEFAULT false,
    "communityReplies" BOOLEAN NOT NULL DEFAULT false,
    "timezone" TEXT NOT NULL DEFAULT 'UTC',
    "dailyReminderHourLocal" INTEGER NOT NULL DEFAULT 9,
    "weeklyReflectionDayLocal" INTEGER NOT NULL DEFAULT 1,
    "weeklyReflectionHourLocal" INTEGER NOT NULL DEFAULT 18,
    "communityReplyCooldownMinutes" INTEGER NOT NULL DEFAULT 30,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "UserNotificationSettings_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NotificationDispatchLog" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "type" "NotificationType" NOT NULL,
    "status" "NotificationDeliveryStatus" NOT NULL DEFAULT 'SENT',
    "channel" TEXT NOT NULL DEFAULT 'IN_APP',
    "scheduledAtUtc" TIMESTAMP(3) NOT NULL,
    "dispatchedAtUtc" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "dedupeKey" TEXT,
    "payload" JSONB,
    "reason" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NotificationDispatchLog_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserHealthConnection" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "provider" "HealthProvider" NOT NULL DEFAULT 'HEALTH_CONNECT',
    "status" "HealthConnectionStatus" NOT NULL DEFAULT 'ACTIVE',
    "grantedScopes" TEXT[],
    "deviceInstallId" TEXT NOT NULL,
    "lastSyncedAt" TIMESTAMP(3),
    "lastCursor" TEXT,
    "revokedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "UserHealthConnection_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "HealthSyncBatch" (
    "id" UUID NOT NULL,
    "connectionId" UUID NOT NULL,
    "startedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "completedAt" TIMESTAMP(3),
    "status" "SyncBatchStatus" NOT NULL DEFAULT 'STARTED',
    "recordsReceived" INTEGER NOT NULL DEFAULT 0,
    "errorMessage" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "HealthSyncBatch_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "HealthRecord" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "connectionId" UUID NOT NULL,
    "syncBatchId" UUID,
    "externalRecordId" TEXT NOT NULL,
    "type" "HealthRecordType" NOT NULL,
    "startTime" TIMESTAMP(3) NOT NULL,
    "endTime" TIMESTAMP(3),
    "value" DECIMAL(12,4),
    "unit" TEXT,
    "sourceApp" TEXT,
    "metadata" JSONB,
    "sourceUpdatedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "HealthRecord_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionEntry" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "inputType" "NutritionInputType" NOT NULL,
    "rawText" TEXT,
    "consumedAt" TIMESTAMP(3) NOT NULL,
    "status" "NutritionEntryStatus" NOT NULL DEFAULT 'PENDING',
    "totalCalories" INTEGER,
    "totalProteinG" DECIMAL(8,2),
    "totalCarbsG" DECIMAL(8,2),
    "totalFatG" DECIMAL(8,2),
    "mealType" "MealType",
    "mealContext" "NutritionMealContext",
    "dataSource" "NutritionDataSource" NOT NULL DEFAULT 'AI_TEXT',
    "notes" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionEntry_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionImage" (
    "id" UUID NOT NULL,
    "entryId" UUID NOT NULL,
    "storageUrl" TEXT NOT NULL,
    "mimeType" TEXT,
    "width" INTEGER,
    "height" INTEGER,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionImage_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionItem" (
    "id" UUID NOT NULL,
    "entryId" UUID NOT NULL,
    "name" TEXT NOT NULL,
    "quantity" DECIMAL(10,2),
    "unit" TEXT,
    "calories" INTEGER NOT NULL,
    "proteinG" DECIMAL(8,2),
    "carbsG" DECIMAL(8,2),
    "fatG" DECIMAL(8,2),
    "confidence" DECIMAL(5,4),
    "fiberG" DECIMAL(8,2),
    "sodiumMg" DECIMAL(10,2),
    "sugarG" DECIMAL(8,2),
    "saturatedFatG" DECIMAL(8,2),
    "cholesterolMg" DECIMAL(10,2),
    "potassiumMg" DECIMAL(10,2),
    "vitaminCMg" DECIMAL(8,2),
    "ironMg" DECIMAL(8,2),
    "calciumMg" DECIMAL(10,2),
    "glycemicIndex" INTEGER,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionItem_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionAiAnalysis" (
    "id" UUID NOT NULL,
    "entryId" UUID NOT NULL,
    "modelName" TEXT NOT NULL,
    "modelVersion" TEXT,
    "promptVersion" TEXT,
    "status" "NutritionEntryStatus" NOT NULL DEFAULT 'PROCESSED',
    "confidence" DECIMAL(5,4),
    "rawResponse" JSONB,
    "errorMessage" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionAiAnalysis_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "MealTemplate" (
    "id" UUID NOT NULL,
    "slug" TEXT NOT NULL,
    "name" TEXT NOT NULL,
    "description" TEXT,
    "mealType" "MealType" NOT NULL,
    "calories" INTEGER NOT NULL,
    "proteinG" DECIMAL(8,2),
    "carbsG" DECIMAL(8,2),
    "fatG" DECIMAL(8,2),
    "fiberG" DECIMAL(8,2),
    "prepTimeMin" INTEGER NOT NULL,
    "servings" INTEGER NOT NULL DEFAULT 1,
    "goalTags" TEXT[],
    "dietTags" TEXT[],
    "cuisineTags" TEXT[],
    "ingredients" JSONB NOT NULL,
    "steps" JSONB NOT NULL,
    "imageUrl" TEXT,
    "youtubeSearchQuery" TEXT,
    "videoUrls" TEXT[] DEFAULT ARRAY[]::TEXT[],
    "source" "MealTemplateSource" NOT NULL DEFAULT 'CURATED',
    "isActive" BOOLEAN NOT NULL DEFAULT true,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "MealTemplate_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserNutritionGoal" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "dailyCalorieTarget" INTEGER NOT NULL DEFAULT 2000,
    "dailyProteinG" DECIMAL(8,2),
    "dailyCarbsG" DECIMAL(8,2),
    "dailyFatG" DECIMAL(8,2),
    "dailyFiberG" DECIMAL(8,2),
    "dailyWaterMl" INTEGER NOT NULL DEFAULT 2000,
    "dailySugarG" DECIMAL(8,2),
    "dailySodiumMg" DECIMAL(10,2),
    "dailyCholesterolMg" DECIMAL(10,2),
    "trackingMode" TEXT NOT NULL DEFAULT 'basic',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "UserNutritionGoal_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionDailySummary" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "date" DATE NOT NULL,
    "totalCalories" INTEGER NOT NULL DEFAULT 0,
    "totalProteinG" DECIMAL(8,2) NOT NULL DEFAULT 0,
    "totalCarbsG" DECIMAL(8,2) NOT NULL DEFAULT 0,
    "totalFatG" DECIMAL(8,2) NOT NULL DEFAULT 0,
    "totalFiberG" DECIMAL(8,2),
    "totalSodiumMg" DECIMAL(10,2),
    "totalSugarG" DECIMAL(8,2),
    "waterMl" INTEGER NOT NULL DEFAULT 0,
    "entryCount" INTEGER NOT NULL DEFAULT 0,
    "calorieGoal" INTEGER,
    "proteinGoalG" DECIMAL(8,2),
    "goalMetAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionDailySummary_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "NutritionHealthCorrelation" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "nutritionDate" DATE NOT NULL,
    "healthRecordId" UUID,
    "activityType" TEXT,
    "caloriesBurned" INTEGER,
    "netCalories" INTEGER,
    "proteinAdequacy" DECIMAL(5,2),
    "hydrationScore" DECIMAL(5,2),
    "notes" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "NutritionHealthCorrelation_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "WaterIntakeLog" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "amountMl" INTEGER NOT NULL,
    "loggedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "WaterIntakeLog_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "UserApiKeys" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "geminiApiKey" TEXT,
    "groqApiKey" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "UserApiKeys_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "AgentDefinition" (
    "id" TEXT NOT NULL,
    "agentId" TEXT NOT NULL,
    "description" TEXT,
    "version" TEXT NOT NULL DEFAULT '1.0.0',
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "AgentDefinition_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "AgentRun" (
    "id" TEXT NOT NULL,
    "agentDefinitionId" TEXT NOT NULL,
    "userId" UUID NOT NULL,
    "status" "AgentRunStatus" NOT NULL DEFAULT 'RUNNING',
    "input" JSONB,
    "output" JSONB,
    "error" JSONB,
    "startedAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "endedAt" TIMESTAMP(3),
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "AgentRun_pkey" PRIMARY KEY ("id")
);

-- CreateTable
CREATE TABLE "AgentEvent" (
    "id" TEXT NOT NULL,
    "runId" TEXT NOT NULL,
    "type" "AgentEventType" NOT NULL,
    "payload" JSONB,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,

    CONSTRAINT "AgentEvent_pkey" PRIMARY KEY ("id")
);

-- CreateIndex
CREATE UNIQUE INDEX "User_email_key" ON "User"("email");

-- CreateIndex
CREATE UNIQUE INDEX "User_username_key" ON "User"("username");

-- CreateIndex
CREATE UNIQUE INDEX "WorkspaceMember_workspaceId_userId_key" ON "WorkspaceMember"("workspaceId", "userId");

-- CreateIndex
CREATE INDEX "CoachAssignment_coachId_status_idx" ON "CoachAssignment"("coachId", "status");

-- CreateIndex
CREATE INDEX "CoachAssignment_memberId_status_idx" ON "CoachAssignment"("memberId", "status");

-- CreateIndex
CREATE INDEX "CoachAssignment_workspaceId_idx" ON "CoachAssignment"("workspaceId");

-- CreateIndex
CREATE UNIQUE INDEX "CoachAssignment_coachId_memberId_key" ON "CoachAssignment"("coachId", "memberId");

-- CreateIndex
CREATE UNIQUE INDEX "ExerciseMedia_normalizedName_key" ON "ExerciseMedia"("normalizedName");

-- CreateIndex
CREATE INDEX "ChallengeParticipation_userId_idx" ON "ChallengeParticipation"("userId");

-- CreateIndex
CREATE UNIQUE INDEX "ChallengeParticipation_challengeId_userId_key" ON "ChallengeParticipation"("challengeId", "userId");

-- CreateIndex
CREATE INDEX "ChallengeCheckIn_challengeId_checkInDate_idx" ON "ChallengeCheckIn"("challengeId", "checkInDate");

-- CreateIndex
CREATE UNIQUE INDEX "ChallengeCheckIn_participationId_checkInDate_key" ON "ChallengeCheckIn"("participationId", "checkInDate");

-- CreateIndex
CREATE INDEX "Post_parentPostId_idx" ON "Post"("parentPostId");

-- CreateIndex
CREATE UNIQUE INDEX "Reaction_postId_userId_key" ON "Reaction"("postId", "userId");

-- CreateIndex
CREATE INDEX "CoachFeedbackRequest_userId_createdAt_idx" ON "CoachFeedbackRequest"("userId", "createdAt");

-- CreateIndex
CREATE INDEX "CoachFeedbackRequest_status_createdAt_idx" ON "CoachFeedbackRequest"("status", "createdAt");

-- CreateIndex
CREATE UNIQUE INDEX "UserNotificationSettings_userId_key" ON "UserNotificationSettings"("userId");

-- CreateIndex
CREATE INDEX "UserNotificationSettings_timezone_idx" ON "UserNotificationSettings"("timezone");

-- CreateIndex
CREATE INDEX "NotificationDispatchLog_userId_type_dispatchedAtUtc_idx" ON "NotificationDispatchLog"("userId", "type", "dispatchedAtUtc");

-- CreateIndex
CREATE UNIQUE INDEX "NotificationDispatchLog_dedupeKey_key" ON "NotificationDispatchLog"("dedupeKey");

-- CreateIndex
CREATE INDEX "UserHealthConnection_userId_provider_idx" ON "UserHealthConnection"("userId", "provider");

-- CreateIndex
CREATE UNIQUE INDEX "UserHealthConnection_userId_provider_deviceInstallId_key" ON "UserHealthConnection"("userId", "provider", "deviceInstallId");

-- CreateIndex
CREATE INDEX "HealthSyncBatch_connectionId_startedAt_idx" ON "HealthSyncBatch"("connectionId", "startedAt");

-- CreateIndex
CREATE INDEX "HealthRecord_userId_type_startTime_idx" ON "HealthRecord"("userId", "type", "startTime");

-- CreateIndex
CREATE UNIQUE INDEX "HealthRecord_connectionId_externalRecordId_type_key" ON "HealthRecord"("connectionId", "externalRecordId", "type");

-- CreateIndex
CREATE INDEX "NutritionEntry_userId_consumedAt_idx" ON "NutritionEntry"("userId", "consumedAt");

-- CreateIndex
CREATE INDEX "NutritionEntry_status_idx" ON "NutritionEntry"("status");

-- CreateIndex
CREATE INDEX "NutritionEntry_userId_mealType_idx" ON "NutritionEntry"("userId", "mealType");

-- CreateIndex
CREATE INDEX "NutritionItem_entryId_idx" ON "NutritionItem"("entryId");

-- CreateIndex
CREATE INDEX "NutritionAiAnalysis_entryId_createdAt_idx" ON "NutritionAiAnalysis"("entryId", "createdAt");

-- CreateIndex
CREATE UNIQUE INDEX "MealTemplate_slug_key" ON "MealTemplate"("slug");

-- CreateIndex
CREATE INDEX "MealTemplate_mealType_isActive_idx" ON "MealTemplate"("mealType", "isActive");

-- CreateIndex
CREATE INDEX "MealTemplate_calories_idx" ON "MealTemplate"("calories");

-- CreateIndex
CREATE INDEX "MealTemplate_proteinG_idx" ON "MealTemplate"("proteinG");

-- CreateIndex
CREATE INDEX "MealTemplate_isActive_source_idx" ON "MealTemplate"("isActive", "source");

-- CreateIndex
CREATE UNIQUE INDEX "UserNutritionGoal_userId_key" ON "UserNutritionGoal"("userId");

-- CreateIndex
CREATE INDEX "NutritionDailySummary_userId_date_idx" ON "NutritionDailySummary"("userId", "date");

-- CreateIndex
CREATE UNIQUE INDEX "NutritionDailySummary_userId_date_key" ON "NutritionDailySummary"("userId", "date");

-- CreateIndex
CREATE INDEX "NutritionHealthCorrelation_userId_nutritionDate_idx" ON "NutritionHealthCorrelation"("userId", "nutritionDate");

-- CreateIndex
CREATE INDEX "WaterIntakeLog_userId_loggedAt_idx" ON "WaterIntakeLog"("userId", "loggedAt");

-- CreateIndex
CREATE UNIQUE INDEX "UserApiKeys_userId_key" ON "UserApiKeys"("userId");

-- CreateIndex
CREATE UNIQUE INDEX "AgentDefinition_agentId_key" ON "AgentDefinition"("agentId");

-- CreateIndex
CREATE INDEX "AgentRun_userId_startedAt_idx" ON "AgentRun"("userId", "startedAt");

-- CreateIndex
CREATE INDEX "AgentRun_agentDefinitionId_startedAt_idx" ON "AgentRun"("agentDefinitionId", "startedAt");

-- CreateIndex
CREATE INDEX "AgentEvent_runId_createdAt_idx" ON "AgentEvent"("runId", "createdAt");

-- AddForeignKey
ALTER TABLE "Workspace" ADD CONSTRAINT "Workspace_ownerId_fkey" FOREIGN KEY ("ownerId") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WorkspaceMember" ADD CONSTRAINT "WorkspaceMember_workspaceId_fkey" FOREIGN KEY ("workspaceId") REFERENCES "Workspace"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WorkspaceMember" ADD CONSTRAINT "WorkspaceMember_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachAssignment" ADD CONSTRAINT "CoachAssignment_coachId_fkey" FOREIGN KEY ("coachId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachAssignment" ADD CONSTRAINT "CoachAssignment_memberId_fkey" FOREIGN KEY ("memberId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachAssignment" ADD CONSTRAINT "CoachAssignment_workspaceId_fkey" FOREIGN KEY ("workspaceId") REFERENCES "Workspace"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CommunityGroup" ADD CONSTRAINT "CommunityGroup_ownerId_fkey" FOREIGN KEY ("ownerId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Challenge" ADD CONSTRAINT "Challenge_groupId_fkey" FOREIGN KEY ("groupId") REFERENCES "CommunityGroup"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Challenge" ADD CONSTRAINT "Challenge_creatorId_fkey" FOREIGN KEY ("creatorId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ChallengeParticipation" ADD CONSTRAINT "ChallengeParticipation_challengeId_fkey" FOREIGN KEY ("challengeId") REFERENCES "Challenge"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ChallengeParticipation" ADD CONSTRAINT "ChallengeParticipation_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ChallengeCheckIn" ADD CONSTRAINT "ChallengeCheckIn_challengeId_fkey" FOREIGN KEY ("challengeId") REFERENCES "Challenge"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "ChallengeCheckIn" ADD CONSTRAINT "ChallengeCheckIn_participationId_fkey" FOREIGN KEY ("participationId") REFERENCES "ChallengeParticipation"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Post" ADD CONSTRAINT "Post_authorId_fkey" FOREIGN KEY ("authorId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Post" ADD CONSTRAINT "Post_groupId_fkey" FOREIGN KEY ("groupId") REFERENCES "CommunityGroup"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Post" ADD CONSTRAINT "Post_challengeId_fkey" FOREIGN KEY ("challengeId") REFERENCES "Challenge"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Post" ADD CONSTRAINT "Post_parentPostId_fkey" FOREIGN KEY ("parentPostId") REFERENCES "Post"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Reaction" ADD CONSTRAINT "Reaction_postId_fkey" FOREIGN KEY ("postId") REFERENCES "Post"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Reaction" ADD CONSTRAINT "Reaction_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Product" ADD CONSTRAINT "Product_creatorId_fkey" FOREIGN KEY ("creatorId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Purchase" ADD CONSTRAINT "Purchase_buyerId_fkey" FOREIGN KEY ("buyerId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "Purchase" ADD CONSTRAINT "Purchase_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachFeedbackRequest" ADD CONSTRAINT "CoachFeedbackRequest_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachFeedbackRequest" ADD CONSTRAINT "CoachFeedbackRequest_productId_fkey" FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "CoachFeedbackRequest" ADD CONSTRAINT "CoachFeedbackRequest_purchaseId_fkey" FOREIGN KEY ("purchaseId") REFERENCES "Purchase"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UserNotificationSettings" ADD CONSTRAINT "UserNotificationSettings_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NotificationDispatchLog" ADD CONSTRAINT "NotificationDispatchLog_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UserHealthConnection" ADD CONSTRAINT "UserHealthConnection_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "HealthSyncBatch" ADD CONSTRAINT "HealthSyncBatch_connectionId_fkey" FOREIGN KEY ("connectionId") REFERENCES "UserHealthConnection"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "HealthRecord" ADD CONSTRAINT "HealthRecord_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "HealthRecord" ADD CONSTRAINT "HealthRecord_connectionId_fkey" FOREIGN KEY ("connectionId") REFERENCES "UserHealthConnection"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "HealthRecord" ADD CONSTRAINT "HealthRecord_syncBatchId_fkey" FOREIGN KEY ("syncBatchId") REFERENCES "HealthSyncBatch"("id") ON DELETE SET NULL ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionEntry" ADD CONSTRAINT "NutritionEntry_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionImage" ADD CONSTRAINT "NutritionImage_entryId_fkey" FOREIGN KEY ("entryId") REFERENCES "NutritionEntry"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionItem" ADD CONSTRAINT "NutritionItem_entryId_fkey" FOREIGN KEY ("entryId") REFERENCES "NutritionEntry"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionAiAnalysis" ADD CONSTRAINT "NutritionAiAnalysis_entryId_fkey" FOREIGN KEY ("entryId") REFERENCES "NutritionEntry"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UserNutritionGoal" ADD CONSTRAINT "UserNutritionGoal_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionDailySummary" ADD CONSTRAINT "NutritionDailySummary_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "NutritionHealthCorrelation" ADD CONSTRAINT "NutritionHealthCorrelation_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "WaterIntakeLog" ADD CONSTRAINT "WaterIntakeLog_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "UserApiKeys" ADD CONSTRAINT "UserApiKeys_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "AgentRun" ADD CONSTRAINT "AgentRun_agentDefinitionId_fkey" FOREIGN KEY ("agentDefinitionId") REFERENCES "AgentDefinition"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "AgentRun" ADD CONSTRAINT "AgentRun_userId_fkey" FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE RESTRICT ON UPDATE CASCADE;

-- AddForeignKey
ALTER TABLE "AgentEvent" ADD CONSTRAINT "AgentEvent_runId_fkey" FOREIGN KEY ("runId") REFERENCES "AgentRun"("id") ON DELETE CASCADE ON UPDATE CASCADE;

