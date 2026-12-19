-- SteadyAI Deterministic Golden Seed (Anchor UTC Date: 2026-12-07)
-- Counts per implementation plan Section 6:
--   1 admin, 2 coaches, 4 members, 1 coach assignment per member,
--   1 active challenge + community group, 10 check-ins, 6 nutrition entries,
--   3 workout session records (+ preferences & vitals), 5 community posts,
--   2 products, 2 feedback requests.
-- Password for all seeded users: "SteadyPass123!"

INSERT INTO "User" (
  "id", "email", "username", "displayName", "primaryGoal", "experienceLevel",
  "dietaryPreferences", "timeAvailability", "onboardingCompleted",
  "createdAt", "updatedAt", "passwordHash", "role"
) VALUES
  (
    '10000000-0000-4000-8000-000000000001',
    'admin@seed.steadyai.test',
    'seed_admin',
    'Seed Admin',
    'Consistency',
    'advanced',
    ARRAY[]::TEXT[],
    '45 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'ADMIN'::"UserRole"
  ),
  (
    '20000000-0000-4000-8000-000000000001',
    'coach1@seed.steadyai.test',
    'seed_coach1',
    'Seed Coach One',
    'Strength',
    'advanced',
    ARRAY[]::TEXT[],
    '60 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'COACH'::"UserRole"
  ),
  (
    '20000000-0000-4000-8000-000000000002',
    'coach2@seed.steadyai.test',
    'seed_coach2',
    'Seed Coach Two',
    'Fat Loss',
    'advanced',
    ARRAY['plant-based']::TEXT[],
    '45 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'COACH'::"UserRole"
  ),
  (
    '30000000-0000-4000-8000-000000000001',
    'member1@seed.steadyai.test',
    'seed_member1',
    'Seed Member One',
    'Build strength',
    'intermediate',
    ARRAY['high-protein']::TEXT[],
    '45 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '30000000-0000-4000-8000-000000000002',
    'member2@seed.steadyai.test',
    'seed_member2',
    'Seed Member Two',
    'Lose weight',
    'beginner',
    ARRAY[]::TEXT[],
    '30 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '30000000-0000-4000-8000-000000000003',
    'member3@seed.steadyai.test',
    'seed_member3',
    'Seed Member Three',
    'Mobility',
    'beginner',
    ARRAY['vegan']::TEXT[],
    '20 min',
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '30000000-0000-4000-8000-000000000004',
    'member4@seed.steadyai.test',
    'seed_member4',
    'Seed Member Four',
    NULL,
    NULL,
    ARRAY[]::TEXT[],
    NULL,
    false,
    '2026-12-01 00:00:00.000',
    '2026-12-07 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  );

INSERT INTO "User" (
  "id", "email", "username", "displayName", "onboardingCompleted",
  "deactivatedAt", "createdAt", "updatedAt", "passwordHash", "role"
) VALUES
  (
    '39000000-0000-4000-8000-000000000009',
    'deactivated@seed.steadyai.test',
    'seed_deactivated',
    'Seed Deactivated User',
    true,
    '2026-12-06 00:00:00.000',
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  );

INSERT INTO "Workspace" ("id", "name", "ownerId", "createdAt", "updatedAt") VALUES
  ('ws-admin-1', 'Seed Admin''s Personal Space', '10000000-0000-4000-8000-000000000001', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-coach-1', 'Seed Coach One''s Personal Space', '20000000-0000-4000-8000-000000000001', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-coach-2', 'Seed Coach Two''s Personal Space', '20000000-0000-4000-8000-000000000002', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-member-1', 'Seed Member One''s Personal Space', '30000000-0000-4000-8000-000000000001', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-member-2', 'Seed Member Two''s Personal Space', '30000000-0000-4000-8000-000000000002', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-member-3', 'Seed Member Three''s Personal Space', '30000000-0000-4000-8000-000000000003', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-member-4', 'Seed Member Four''s Personal Space', '30000000-0000-4000-8000-000000000004', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000');

INSERT INTO "WorkspaceMember" ("id", "workspaceId", "userId", "role", "createdAt") VALUES
  ('wsm-admin-1', 'ws-admin-1', '10000000-0000-4000-8000-000000000001', 'ADMIN'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-coach-1', 'ws-coach-1', '20000000-0000-4000-8000-000000000001', 'COACH'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-coach-2', 'ws-coach-2', '20000000-0000-4000-8000-000000000002', 'COACH'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-member-1', 'ws-member-1', '30000000-0000-4000-8000-000000000001', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-member-2', 'ws-member-2', '30000000-0000-4000-8000-000000000002', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-member-3', 'ws-member-3', '30000000-0000-4000-8000-000000000003', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-member-4', 'ws-member-4', '30000000-0000-4000-8000-000000000004', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000');

INSERT INTO "CoachAssignment" ("id", "coachId", "memberId", "workspaceId", "status", "assignedAt", "createdAt", "updatedAt") VALUES
  ('41000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 'ws-coach-1', 'ACTIVE'::"CoachAssignmentStatus", '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('41000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000002', 'ws-coach-1', 'ACTIVE'::"CoachAssignmentStatus", '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('41000000-0000-4000-8000-000000000003', '20000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000003', 'ws-coach-2', 'ACTIVE'::"CoachAssignmentStatus", '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('41000000-0000-4000-8000-000000000004', '20000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000004', 'ws-coach-2', 'ACTIVE'::"CoachAssignmentStatus", '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "CommunityGroup" ("id", "name", "description", "ownerId", "createdAt", "updatedAt") VALUES
  ('40000000-0000-4000-8000-000000000001', 'General Challenges', 'Shared seed accountability community group.', '20000000-0000-4000-8000-000000000001', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "Challenge" (
  "id", "groupId", "creatorId", "title", "description", "dailyTaskDescription",
  "startsAt", "endsAt", "status", "createdAt", "updatedAt"
) VALUES
  (
    '50000000-0000-4000-8000-000000000001',
    '40000000-0000-4000-8000-000000000001',
    '20000000-0000-4000-8000-000000000001',
    'Starter 30-Day Challenge',
    'Show up daily for 30 days.',
    'Complete your daily habit or workout.',
    '2026-12-01 00:00:00.000',
    '2027-01-31 00:00:00.000',
    'ACTIVE'::"ChallengeStatus",
    '2026-12-01 00:00:00.000',
    '2026-12-01 00:00:00.000'
  );

INSERT INTO "ChallengeParticipation" ("id", "challengeId", "userId", "status", "createdAt", "updatedAt") VALUES
  ('51000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 'JOINED'::"ParticipationStatus", '2026-12-01 01:00:00.000', '2026-12-01 01:00:00.000'),
  ('51000000-0000-4000-8000-000000000002', '50000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000002', 'JOINED'::"ParticipationStatus", '2026-12-01 02:00:00.000', '2026-12-01 02:00:00.000'),
  ('51000000-0000-4000-8000-000000000003', '50000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000003', 'JOINED'::"ParticipationStatus", '2026-12-01 03:00:00.000', '2026-12-01 03:00:00.000');

-- 10 ChallengeCheckIns: member_1 (5 days incl anchor 2026-12-07), member_2 (3 days ending 2026-12-06), member_3 (2 earlier days)
INSERT INTO "ChallengeCheckIn" ("id", "challengeId", "participationId", "checkInDate", "participationStatus", "createdAt", "updatedAt") VALUES
  ('52000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000001', '2026-12-07 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-07 08:00:00.000', '2026-12-07 08:00:00.000'),
  ('52000000-0000-4000-8000-000000000002', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000001', '2026-12-06 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-06 08:00:00.000', '2026-12-06 08:00:00.000'),
  ('52000000-0000-4000-8000-000000000003', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000001', '2026-12-05 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-05 08:00:00.000', '2026-12-05 08:00:00.000'),
  ('52000000-0000-4000-8000-000000000004', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000001', '2026-12-04 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-04 08:00:00.000', '2026-12-04 08:00:00.000'),
  ('52000000-0000-4000-8000-000000000005', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000001', '2026-12-03 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-03 08:00:00.000', '2026-12-03 08:00:00.000'),
  ('52000000-0000-4000-8000-000000000006', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000002', '2026-12-06 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-06 09:00:00.000', '2026-12-06 09:00:00.000'),
  ('52000000-0000-4000-8000-000000000007', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000002', '2026-12-05 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-05 09:00:00.000', '2026-12-05 09:00:00.000'),
  ('52000000-0000-4000-8000-000000000008', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000002', '2026-12-04 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-04 09:00:00.000', '2026-12-04 09:00:00.000'),
  ('52000000-0000-4000-8000-000000000009', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000003', '2026-12-02 00:00:00.000', 'COMPLETED'::"DailyParticipationStatus", '2026-12-02 09:00:00.000', '2026-12-02 09:00:00.000'),
  ('52000000-0000-4000-8000-000000000010', '50000000-0000-4000-8000-000000000001', '51000000-0000-4000-8000-000000000003', '2026-12-01 00:00:00.000', 'PARTIAL'::"DailyParticipationStatus", '2026-12-01 09:00:00.000', '2026-12-01 09:00:00.000');

-- 6 NutritionEntries + items + analyses + goals + daily summaries + water
INSERT INTO "UserNutritionGoal" (
  "id", "userId", "dailyCalorieTarget", "dailyProteinG", "dailyCarbsG", "dailyFatG",
  "dailyFiberG", "dailyWaterMl", "trackingMode", "createdAt", "updatedAt"
) VALUES
  ('60000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 2100, 165.00, 220.00, 70.00, 30.00, 2500, 'basic', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "NutritionEntry" (
  "id", "userId", "inputType", "rawText", "consumedAt", "status",
  "totalCalories", "totalProteinG", "totalCarbsG", "totalFatG", "mealType", "dataSource", "createdAt", "updatedAt"
) VALUES
  ('61000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 'TEXT'::"NutritionInputType", '2 eggs and oatmeal', '2026-12-07 08:30:00.000', 'PROCESSED'::"NutritionEntryStatus", 420, 26.00, 48.00, 14.00, 'BREAKFAST'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-07 08:30:00.000', '2026-12-07 08:30:00.000'),
  ('61000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000001', 'TEXT'::"NutritionInputType", 'Grilled chicken rice bowl', '2026-12-07 13:00:00.000', 'PROCESSED'::"NutritionEntryStatus", 650, 48.00, 68.00, 18.00, 'LUNCH'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-07 13:00:00.000', '2026-12-07 13:00:00.000'),
  ('61000000-0000-4000-8000-000000000003', '30000000-0000-4000-8000-000000000001', 'TEXT'::"NutritionInputType", 'Salmon and quinoa', '2026-12-06 19:00:00.000', 'PROCESSED'::"NutritionEntryStatus", 700, 44.00, 52.00, 28.00, 'DINNER'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-06 19:00:00.000', '2026-12-06 19:00:00.000'),
  ('61000000-0000-4000-8000-000000000004', '30000000-0000-4000-8000-000000000001', 'TEXT'::"NutritionInputType", 'Greek yogurt berries', '2026-12-06 10:00:00.000', 'PROCESSED'::"NutritionEntryStatus", 240, 20.00, 24.00, 5.00, 'SNACK'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-06 10:00:00.000', '2026-12-06 10:00:00.000'),
  ('61000000-0000-4000-8000-000000000005', '30000000-0000-4000-8000-000000000001', 'TEXT'::"NutritionInputType", 'Turkey wrap', '2026-12-05 12:30:00.000', 'PROCESSED'::"NutritionEntryStatus", 490, 34.00, 45.00, 16.00, 'LUNCH'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-05 12:30:00.000', '2026-12-05 12:30:00.000'),
  ('61000000-0000-4000-8000-000000000006', '30000000-0000-4000-8000-000000000002', 'TEXT'::"NutritionInputType", 'Banana smoothie', '2026-12-07 09:00:00.000', 'PROCESSED'::"NutritionEntryStatus", 310, 15.00, 48.00, 6.00, 'BREAKFAST'::"MealType", 'AI_TEXT'::"NutritionDataSource", '2026-12-07 09:00:00.000', '2026-12-07 09:00:00.000');

INSERT INTO "NutritionItem" (
  "id", "entryId", "name", "quantity", "unit", "calories", "proteinG", "carbsG", "fatG", "confidence", "createdAt", "updatedAt"
) VALUES
  ('62000000-0000-4000-8000-000000000001', '61000000-0000-4000-8000-000000000001', 'Eggs & Oatmeal', 1.00, 'bowl', 420, 26.00, 48.00, 14.00, 0.9000, '2026-12-07 08:30:00.000', '2026-12-07 08:30:00.000'),
  ('62000000-0000-4000-8000-000000000002', '61000000-0000-4000-8000-000000000002', 'Chicken Rice Bowl', 1.00, 'bowl', 650, 48.00, 68.00, 18.00, 0.9200, '2026-12-07 13:00:00.000', '2026-12-07 13:00:00.000');

INSERT INTO "NutritionDailySummary" (
  "id", "userId", "date", "totalCalories", "totalProteinG", "totalCarbsG", "totalFatG",
  "waterMl", "entryCount", "calorieGoal", "proteinGoalG", "createdAt", "updatedAt"
) VALUES
  ('63000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', '2026-12-07', 1070, 74.00, 116.00, 32.00, 500, 2, 2100, 165.00, '2026-12-07 08:30:00.000', '2026-12-07 13:00:00.000');

INSERT INTO "WaterIntakeLog" ("id", "userId", "amountMl", "loggedAt", "createdAt", "updatedAt") VALUES
  ('64000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 500, '2026-12-07 09:00:00.000', '2026-12-07 09:00:00.000', '2026-12-07 09:00:00.000');

-- Health connections + SyncBatch + 3 workouts (+ preferences & vitals)
INSERT INTO "UserHealthConnection" (
  "id", "userId", "provider", "status", "grantedScopes", "deviceInstallId", "lastSyncedAt", "createdAt", "updatedAt"
) VALUES
  ('70000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 'HEALTH_CONNECT'::"HealthProvider", 'ACTIVE'::"HealthConnectionStatus", ARRAY['write_workout_summary', 'read_steps']::TEXT[], 'steadyai-workout-widget', '2026-12-07 11:00:00.000', '2026-12-01 00:00:00.000', '2026-12-07 11:00:00.000');

INSERT INTO "HealthSyncBatch" (
  "id", "connectionId", "startedAt", "completedAt", "status", "recordsReceived", "createdAt", "updatedAt"
) VALUES
  ('71000000-0000-4000-8000-000000000001', '70000000-0000-4000-8000-000000000001', '2026-12-07 11:00:00.000', '2026-12-07 11:00:05.000', 'COMPLETED'::"SyncBatchStatus", 6, '2026-12-07 11:00:00.000', '2026-12-07 11:00:05.000');

INSERT INTO "HealthRecord" (
  "id", "userId", "connectionId", "syncBatchId", "externalRecordId", "type",
  "startTime", "endTime", "value", "unit", "sourceApp", "metadata", "sourceUpdatedAt", "createdAt", "updatedAt"
) VALUES
  (
    '72000000-0000-4000-8000-000000000001',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'workout-session:seed-w1',
    'WORKOUT'::"HealthRecordType",
    '2026-12-07 07:00:00.000',
    '2026-12-07 07:35:00.000',
    35.0000,
    'minute',
    'steadyai-workout-widget',
    '{"metric":"workout_session","summaryOnly":true,"completedExercises":5,"totalExercises":5,"totalDurationMinutes":35,"feedback":"JUST_RIGHT","rpeRating":7,"workoutPlan":{"title":"Upper Strength"}}'::jsonb,
    '2026-12-07 07:35:00.000',
    '2026-12-07 07:35:00.000',
    '2026-12-07 07:35:00.000'
  ),
  (
    '72000000-0000-4000-8000-000000000002',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'workout-session:seed-w2',
    'WORKOUT'::"HealthRecordType",
    '2026-12-07 16:00:00.000',
    '2026-12-07 16:20:00.000',
    20.0000,
    'minute',
    'steadyai-workout-widget',
    '{"metric":"workout_session","summaryOnly":true,"completedExercises":3,"totalExercises":4,"totalDurationMinutes":20,"feedback":"TOO_EASY","workoutPlan":{"title":"Core Mobility"}}'::jsonb,
    '2026-12-07 16:20:00.000',
    '2026-12-07 16:20:00.000',
    '2026-12-07 16:20:00.000'
  ),
  (
    '72000000-0000-4000-8000-000000000003',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'workout-session:seed-w3',
    'WORKOUT'::"HealthRecordType",
    '2026-12-06 07:00:00.000',
    '2026-12-06 07:40:00.000',
    40.0000,
    'minute',
    'steadyai-workout-widget',
    '{"metric":"workout_session","summaryOnly":true,"completedExercises":6,"totalExercises":6,"totalDurationMinutes":40,"feedback":"JUST_RIGHT","workoutPlan":{"title":"Lower Strength"}}'::jsonb,
    '2026-12-06 07:40:00.000',
    '2026-12-06 07:40:00.000',
    '2026-12-06 07:40:00.000'
  ),
  (
    '72000000-0000-4000-8000-000000000004',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'workout-preferences',
    'WORKOUT'::"HealthRecordType",
    '2026-12-05 10:00:00.000',
    '2026-12-05 10:00:00.000',
    30.0000,
    'minute',
    'steadyai-mcp-workout-widget',
    '{"metric":"workout_preferences","summaryOnly":true,"preferredDurationMinutes":30,"preferredImpact":"MEDIUM","equipment":"HOME","autoPostCheckIn":true,"updatedAt":"2026-12-05T10:00:00.000Z"}'::jsonb,
    '2026-12-05 10:00:00.000',
    '2026-12-05 10:00:00.000',
    '2026-12-05 10:00:00.000'
  ),
  (
    '72000000-0000-4000-8000-000000000005',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'steps-2026-12-07',
    'STEPS'::"HealthRecordType",
    '2026-12-07 10:00:00.000',
    '2026-12-07 10:30:00.000',
    8500.0000,
    'steps',
    'health-connect-stub',
    '{"metric":"steps"}'::jsonb,
    '2026-12-07 10:30:00.000',
    '2026-12-07 10:30:00.000',
    '2026-12-07 10:30:00.000'
  ),
  (
    '72000000-0000-4000-8000-000000000006',
    '30000000-0000-4000-8000-000000000001',
    '70000000-0000-4000-8000-000000000001',
    '71000000-0000-4000-8000-000000000001',
    'rhr-2026-12-07',
    'RESTING_HEART_RATE'::"HealthRecordType",
    '2026-12-07 06:30:00.000',
    '2026-12-07 06:31:00.000',
    62.0000,
    'bpm',
    'health-connect-stub',
    '{"metric":"rhr"}'::jsonb,
    '2026-12-07 06:31:00.000',
    '2026-12-07 06:31:00.000',
    '2026-12-07 06:31:00.000'
  );

-- 5 Posts + Reactions
INSERT INTO "Post" ("id", "authorId", "groupId", "challengeId", "parentPostId", "type", "content", "createdAt", "updatedAt") VALUES
  ('80000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', '40000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', NULL, 'WIN'::"PostType", 'Hit 5 days in a row!', '2026-12-07 10:00:00.000', '2026-12-07 10:00:00.000'),
  ('80000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000002', '40000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', NULL, 'QUESTION'::"PostType", 'Best pre-workout snack under 200 kcal?', '2026-12-07 11:00:00.000', '2026-12-07 11:00:00.000'),
  ('80000000-0000-4000-8000-000000000003', '30000000-0000-4000-8000-000000000003', '40000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', NULL, 'CHECK_IN'::"PostType", 'Completed morning mobility.', '2026-12-07 12:00:00.000', '2026-12-07 12:00:00.000'),
  ('80000000-0000-4000-8000-000000000004', '30000000-0000-4000-8000-000000000002', '40000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', '80000000-0000-4000-8000-000000000001', 'WIN'::"PostType", 'Awesome streak!', '2026-12-07 13:00:00.000', '2026-12-07 13:00:00.000'),
  ('80000000-0000-4000-8000-000000000005', '30000000-0000-4000-8000-000000000003', '40000000-0000-4000-8000-000000000001', '50000000-0000-4000-8000-000000000001', '80000000-0000-4000-8000-000000000001', 'WIN'::"PostType", 'Keep going!', '2026-12-07 14:00:00.000', '2026-12-07 14:00:00.000');

INSERT INTO "Reaction" ("id", "postId", "userId", "type", "createdAt", "updatedAt") VALUES
  ('81000000-0000-4000-8000-000000000001', '80000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000002', 'LIKE'::"ReactionType", '2026-12-07 10:15:00.000', '2026-12-07 10:15:00.000'),
  ('81000000-0000-4000-8000-000000000002', '80000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000001', 'CELEBRATE'::"ReactionType", '2026-12-07 11:15:00.000', '2026-12-07 11:15:00.000');

-- 2 Products, 2 Purchases, 2 CoachFeedbackRequests
INSERT INTO "Product" ("id", "creatorId", "name", "description", "priceCents", "currency", "isActive", "createdAt", "updatedAt") VALUES
  ('90000000-0000-4000-8000-000000000001', '20000000-0000-4000-8000-000000000001', '1:1 Form Check Pack', 'Coach form review bundle', 2900, 'USD', true, '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('90000000-0000-4000-8000-000000000002', '20000000-0000-4000-8000-000000000002', 'Nutrition Macro Review', 'Coach macro check-in', 3900, 'USD', true, '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "Purchase" ("id", "orderId", "buyerId", "productId", "quantity", "totalCents", "status", "purchasedAt", "createdAt", "updatedAt") VALUES
  ('91000000-0000-4000-8000-000000000001', '95000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', '90000000-0000-4000-8000-000000000001', 1, 2900, 'PAID'::"PurchaseStatus", '2026-12-04 00:00:00.000', '2026-12-04 00:00:00.000', '2026-12-04 00:00:00.000'),
  ('91000000-0000-4000-8000-000000000002', '95000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000002', '90000000-0000-4000-8000-000000000002', 1, 3900, 'PAID'::"PurchaseStatus", '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000');

INSERT INTO "CoachFeedbackRequest" (
  "id", "userId", "productId", "purchaseId", "topic", "context", "preferredOutcome",
  "status", "coachReply", "respondedAt", "createdAt", "updatedAt"
) VALUES
  ('92000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', '90000000-0000-4000-8000-000000000001', '91000000-0000-4000-8000-000000000001', 'Squat depth check', 'Feeling tight at bottom', 'Cues to improve depth', 'RESPONDED'::"CoachFeedbackStatus", 'Great depth! Keep knees tracking over toes.', '2026-12-06 15:00:00.000', '2026-12-05 15:00:00.000', '2026-12-06 15:00:00.000'),
  ('92000000-0000-4000-8000-000000000002', '30000000-0000-4000-8000-000000000002', '90000000-0000-4000-8000-000000000002', '91000000-0000-4000-8000-000000000002', 'Missed logs this week', 'Busy travel schedule', 'Simple protein goal', 'REQUESTED'::"CoachFeedbackStatus", NULL, NULL, '2026-12-06 16:00:00.000', '2026-12-06 16:00:00.000');

INSERT INTO "NotificationDispatchLog" (
  "id", "userId", "type", "status", "channel", "scheduledAtUtc", "dispatchedAtUtc", "dedupeKey", "payload", "createdAt", "updatedAt"
) VALUES
  ('93000000-0000-4000-8000-000000000001', '30000000-0000-4000-8000-000000000001', 'COACH_FEEDBACK'::"NotificationType", 'SENT'::"NotificationDeliveryStatus", 'IN_APP', '2026-12-07 12:00:00.000', '2026-12-07 12:00:00.000', 'coach-feedback-seed-1', '{"type":"COACH_FEEDBACK","category":"WEEKLY_CHECKIN","message":"Strong progress this week!"}'::jsonb, '2026-12-07 12:00:00.000', '2026-12-07 12:00:00.000');

INSERT INTO "ExerciseMedia" (
  "id", "normalizedName", "displayName", "thumbnailLabel", "mediaUrl", "mediaType", "gifUrl", "createdAt", "updatedAt"
) VALUES
  ('a1000000-0000-4000-8000-000000000001', 'pushups', 'Push-Ups', 'Push-Ups', '/media/exercises/pushups.gif', 'GIF'::"ExerciseMediaType", '/media/exercises/pushups.gif', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('a1000000-0000-4000-8000-000000000002', 'bodyweight squats', 'Bodyweight Squats', 'Squats', '/media/exercises/squats.gif', 'GIF'::"ExerciseMediaType", '/media/exercises/squats.gif', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "AgentDefinition" ("id", "agentId", "description", "version", "createdAt", "updatedAt") VALUES
  ('agent-def-1', 'habit_coach', 'Habit coaching agent', '1.0.0', '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "AgentRun" ("id", "agentDefinitionId", "userId", "status", "input", "output", "error", "startedAt", "endedAt", "createdAt", "updatedAt") VALUES
  ('agent-run-1', 'agent-def-1', '30000000-0000-4000-8000-000000000001', 'SUCCESS'::"AgentRunStatus", '{"message":"how am i doing?"}'::jsonb, '{"reply":"Great streak!"}'::jsonb, NULL, '2026-12-07 09:00:00.000', '2026-12-07 09:00:02.000', '2026-12-07 09:00:00.000', '2026-12-07 09:00:02.000'),
  ('agent-run-2', 'agent-def-1', '30000000-0000-4000-8000-000000000002', 'FAILURE'::"AgentRunStatus", '{"message":"plan"}'::jsonb, NULL, '{"message":"timeout"}'::jsonb, '2026-12-07 10:00:00.000', '2026-12-07 10:00:05.000', '2026-12-07 10:00:00.000', '2026-12-07 10:00:05.000');

INSERT INTO "AgentEvent" ("id", "runId", "type", "payload", "createdAt") VALUES
  ('agent-evt-1', 'agent-run-1', 'INFO'::"AgentEventType", '{"step":"complete"}'::jsonb, '2026-12-07 09:00:02.000');
