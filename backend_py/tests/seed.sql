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
  ),
  (
    '39000000-0000-4000-8000-000000000010',
    'c2apw@seed.steadyai.test',
    'seed_c2a_pw',
    'Seed C2A Password User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '39000000-0000-4000-8000-000000000011',
    'c2anopw@seed.steadyai.test',
    'seed_c2a_nopw',
    'Seed C2A OAuth User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    NULL,
    'MEMBER'::"UserRole"
  ),
  (
    '39000000-0000-4000-8000-000000000012',
    'c2adel@seed.steadyai.test',
    'seed_c2a_del',
    'Seed C2A Delete User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '39000000-0000-4000-8000-000000000013',
    'c2aci@seed.steadyai.test',
    'seed_c2a_ci',
    'Seed C2A CheckIn User',
    true,
    NULL,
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
  ),
  (
    '50000000-0000-4000-8000-000000000002',
    '40000000-0000-4000-8000-000000000001',
    '20000000-0000-4000-8000-000000000001',
    'Completed Archive Challenge',
    'Inactive challenge for join 404 testing.',
    'Archived daily habit.',
    '2026-10-01 00:00:00.000',
    '2026-10-31 00:00:00.000',
    'COMPLETED'::"ChallengeStatus",
    '2026-10-01 00:00:00.000',
    '2026-10-31 00:00:00.000'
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

-- C2A DailyWellnessCheckIn fixtures for c2a_ci_1 (anchor 2026-12-07) and c2a_del_1
INSERT INTO "DailyWellnessCheckIn" (
  "id", "userId", "checkInDate", "entryDate", "mood", "habits",
  "waterIntakeMl", "physicalActivity", "healthyEating", "sleepQuality", "mindfulness",
  "consistency", "reflection", "reflectionText", "createdAt", "updatedAt"
) VALUES
  ('c2a00000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000013', '2026-12-06', '2026-12-06', 'HAPPY', '{"waterIntakeMl":2000,"physicalActivity":true,"healthyEating":true,"sleepQuality":true,"mindfulness":false}'::jsonb, 2000, true, true, true, false, 'COMPLETED'::"DailyParticipationStatus", 'Solid day', 'Solid day', '2026-12-06 08:00:00.000', '2026-12-06 08:00:00.000'),
  ('c2a00000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000013', '2026-12-01', '2026-12-01', 'energetic', '{"waterIntakeMl":1800,"physicalActivity":true,"healthyEating":false,"sleepQuality":true,"mindfulness":true}'::jsonb, 1800, true, false, true, true, 'PARTIAL'::"DailyParticipationStatus", NULL, NULL, '2026-12-01 08:00:00.000', '2026-12-01 08:00:00.000'),
  ('c2a00000-0000-4000-8000-000000000003', '39000000-0000-4000-8000-000000000013', '2026-11-30', '2026-11-30', 'NEUTRAL', '{"waterIntakeMl":1500,"physicalActivity":false,"healthyEating":true,"sleepQuality":false,"mindfulness":false}'::jsonb, 1500, false, true, false, false, 'PARTIAL'::"DailyParticipationStatus", NULL, NULL, '2026-11-30 08:00:00.000', '2026-11-30 08:00:00.000'),
  ('c2a00000-0000-4000-8000-000000000004', '39000000-0000-4000-8000-000000000013', '2026-11-08', '2026-11-08', 'TIRED', '{"waterIntakeMl":1200,"physicalActivity":false,"healthyEating":false,"sleepQuality":false,"mindfulness":true}'::jsonb, 1200, false, false, false, true, 'SKIPPED'::"DailyParticipationStatus", NULL, NULL, '2026-11-08 08:00:00.000', '2026-11-08 08:00:00.000'),
  ('c2a00000-0000-4000-8000-000000000005', '39000000-0000-4000-8000-000000000013', '2026-11-07', '2026-11-07', 'LOW', '{"waterIntakeMl":900,"physicalActivity":false,"healthyEating":false,"sleepQuality":false,"mindfulness":false}'::jsonb, 900, false, false, false, false, 'SKIPPED'::"DailyParticipationStatus", NULL, NULL, '2026-11-07 08:00:00.000', '2026-11-07 08:00:00.000'),
  ('c2a00000-0000-4000-8000-000000000006', '39000000-0000-4000-8000-000000000012', '2026-12-06', '2026-12-06', 'NEUTRAL', '{"waterIntakeMl":1000,"physicalActivity":true,"healthyEating":false,"sleepQuality":false,"mindfulness":false}'::jsonb, 1000, true, false, false, false, 'COMPLETED'::"DailyParticipationStatus", 'To be deleted', 'To be deleted', '2026-12-06 08:00:00.000', '2026-12-06 08:00:00.000');

-- C2A delete-account verification records for c2a_del_1
INSERT INTO "UserNotificationSettings" (
  "id", "userId", "dailyCheckInReminder", "weeklyReflection", "communityReplies",
  "emailNotifications", "pushNotifications", "challengeUpdates", "aiRecommendations",
  "createdAt", "updatedAt"
) VALUES
  ('c2a10000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', true, true, true, true, false, true, true, '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "Purchase" (
  "id", "orderId", "buyerId", "productId", "quantity", "totalCents", "status",
  "customerName", "customerEmail", "deliveryAddress", "deliveryCity", "deliveryPostalCode", "deliveryCountry",
  "purchasedAt", "createdAt", "updatedAt"
) VALUES
  ('c2a20000-0000-4000-8000-000000000001', 'c2a20000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', '90000000-0000-4000-8000-000000000001', 1, 2900, 'PENDING'::"PurchaseStatus", 'Delete Me', 'c2adel@seed.steadyai.test', '123 Main St', 'Austin', '78701', 'US', '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000');

INSERT INTO "StoreOrder" (
  "id", "userId", "orderNumber", "status", "subtotalCents", "shippingCents", "totalCents", "currency",
  "customerName", "customerEmail", "customerPhone", "shippingAddress", "city", "state", "postalCode", "country",
  "createdAt", "updatedAt"
) VALUES
  ('c2a30000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', 'ORD-C2A-0001', 'CONFIRMED'::"StoreOrderStatus", 2900, 0, 2900, 'USD', 'Delete Me', 'c2adel@seed.steadyai.test', '555-0100', '123 Main St', 'Austin', 'TX', '78701', 'United States', '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000');

INSERT INTO "CartItem" ("id", "userId", "productId", "quantity", "createdAt", "updatedAt") VALUES
  ('c2a40000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', '90000000-0000-4000-8000-000000000001', 1, '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000');

INSERT INTO "WishlistItem" ("id", "userId", "productId", "createdAt") VALUES
  ('c2a50000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', '90000000-0000-4000-8000-000000000002', '2026-12-05 00:00:00.000');

INSERT INTO "AssistantConversation" ("id", "userId", "title", "createdAt", "updatedAt") VALUES
  ('c2a60000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000012', 'Private Chat', '2026-12-05 00:00:00.000', '2026-12-05 00:00:00.000');

INSERT INTO "AssistantMessage" ("id", "conversationId", "role", "content", "createdAt") VALUES
  ('c2a70000-0000-4000-8000-000000000001', 'c2a60000-0000-4000-8000-000000000001', 'USER'::"AssistantMessageRole", 'Hello', '2026-12-05 00:00:00.000');

-- C2B store fixtures: dedicated user c2b_1, 1 inactive product (hidden from public listing/recommendations),
-- cart items (2 active + 1 inactive), wishlist items (1 active + 1 inactive), grouped Purchase rows,
-- standalone newer Purchase row, and legacy StoreOrder + StoreOrderItems.
INSERT INTO "User" (
  "id", "email", "username", "displayName", "onboardingCompleted",
  "deactivatedAt", "createdAt", "updatedAt", "passwordHash", "role"
) VALUES
  (
    '39000000-0000-4000-8000-000000000014',
    'c2b@seed.steadyai.test',
    'seed_c2b',
    'Seed C2B Store User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  );

INSERT INTO "Product" (
  "id", "creatorId", "name", "description", "priceCents", "currency",
  "isActive", "category", "stockCount", "createdAt", "updatedAt"
) VALUES
  (
    '90000000-0000-4000-8000-000000000003',
    '20000000-0000-4000-8000-000000000001',
    'Archived Recovery Band',
    'Limited time archived band',
    1500,
    'USD',
    false,
    'recovery self-care',
    0,
    '2026-11-25 00:00:00.000',
    '2026-11-25 00:00:00.000'
  );

INSERT INTO "CartItem" ("id", "userId", "productId", "quantity", "createdAt", "updatedAt") VALUES
  ('c2b00000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000001', 2, '2026-12-06 08:00:00.000', '2026-12-06 08:00:00.000'),
  ('c2b00000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000002', 1, '2026-12-06 09:00:00.000', '2026-12-06 09:00:00.000'),
  ('c2b00000-0000-4000-8000-000000000003', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000003', 1, '2026-12-06 10:00:00.000', '2026-12-06 10:00:00.000');

INSERT INTO "WishlistItem" ("id", "userId", "productId", "createdAt") VALUES
  ('c2b10000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000001', '2026-12-05 08:00:00.000'),
  ('c2b10000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000003', '2026-12-05 09:00:00.000');

INSERT INTO "Purchase" (
  "id", "orderId", "buyerId", "productId", "quantity", "totalCents", "status",
  "customerName", "customerEmail", "deliveryAddress", "deliveryCity", "deliveryPostalCode", "deliveryCountry",
  "purchasedAt", "createdAt", "updatedAt"
) VALUES
  ('c2b20000-0000-4000-8000-000000000001', 'c2b50000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000001', 2, 5800, 'PENDING'::"PurchaseStatus", 'Seed C2B', 'c2b@seed.steadyai.test', '10 Market St', 'Austin', '78701', 'US', '2026-12-04 10:00:00.000', '2026-12-04 10:00:00.000', '2026-12-04 10:00:00.000'),
  ('c2b20000-0000-4000-8000-000000000002', 'c2b50000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000002', 1, 3900, 'PENDING'::"PurchaseStatus", 'Seed C2B', 'c2b@seed.steadyai.test', '10 Market St', 'Austin', '78701', 'US', '2026-12-04 10:01:00.000', '2026-12-04 10:01:00.000', '2026-12-04 10:01:00.000'),
  ('c2b20000-0000-4000-8000-000000000003', 'c2b50000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000014', '90000000-0000-4000-8000-000000000001', 1, 2900, 'PAID'::"PurchaseStatus", 'Seed C2B', 'c2b@seed.steadyai.test', '10 Market St', 'Austin', '78701', 'US', '2026-12-06 11:00:00.000', '2026-12-06 11:00:00.000', '2026-12-06 11:00:00.000');

INSERT INTO "StoreOrder" (
  "id", "userId", "orderNumber", "status", "subtotalCents", "shippingCents", "totalCents", "currency",
  "customerName", "customerEmail", "customerPhone", "shippingAddress", "city", "state", "postalCode", "country",
  "createdAt", "updatedAt"
) VALUES
  ('c2b30000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000014', 'ORD-C2B-0001', 'CONFIRMED'::"StoreOrderStatus", 4400, 0, 4400, 'USD', 'Seed C2B', 'c2b@seed.steadyai.test', '555-0199', '10 Market St', 'Austin', 'TX', '78701', 'United States', '2026-12-05 12:00:00.000', '2026-12-05 12:00:00.000');

INSERT INTO "StoreOrderItem" (
  "id", "orderId", "productId", "productName", "productImageUrl", "unitPriceCents", "quantity", "totalCents"
) VALUES
  ('c2b40000-0000-4000-8000-000000000001', 'c2b30000-0000-4000-8000-000000000001', '90000000-0000-4000-8000-000000000001', 'Legacy Form Pack', 'https://cdn.example.com/legacy.png', 2900, 1, 2900),
  ('c2b40000-0000-4000-8000-000000000002', 'c2b30000-0000-4000-8000-000000000001', '90000000-0000-4000-8000-000000000003', 'Legacy Recovery Band', NULL, 1500, 1, 1500);

-- Phase 6B assistant fixtures: dedicated user p6b_1 (vegetarian preference enabled),
-- 6 AssistantConversations (tests take: 5 cap, ASSISTANT preview priority, USER fallback, empty preview),
-- and 4 MealTemplates (3 active LUNCH/DINNER + 1 inactive LUNCH; no BREAKFAST so breakfast tests fallback).
INSERT INTO "User" (
  "id", "email", "username", "displayName", "primaryGoal", "experienceLevel",
  "dietaryPreferences", "timeAvailability", "personalizedRecommendations", "onboardingCompleted",
  "deactivatedAt", "createdAt", "updatedAt", "passwordHash", "role"
) VALUES
  (
    '39000000-0000-4000-8000-000000000015',
    'p6b@seed.steadyai.test',
    'seed_p6b',
    'Seed Phase 6B Assistant User',
    'Lean strength',
    'intermediate',
    ARRAY['vegetarian']::TEXT[],
    '30 min',
    true,
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  );

INSERT INTO "Workspace" ("id", "name", "ownerId", "createdAt", "updatedAt") VALUES
  ('ws-p6b-1', 'Seed Phase 6B User''s Personal Space', '39000000-0000-4000-8000-000000000015', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000');

INSERT INTO "WorkspaceMember" ("id", "workspaceId", "userId", "role", "createdAt") VALUES
  ('wsm-p6b-1', 'ws-p6b-1', '39000000-0000-4000-8000-000000000015', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000');

INSERT INTO "AssistantConversation" ("id", "userId", "title", "createdAt", "updatedAt") VALUES
  ('6b000000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000015', 'Morning Strength Chat', '2026-12-06 08:00:00.000', '2026-12-07 14:00:00.000'),
  ('6b000000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000015', 'User Only Chat', '2026-12-06 07:00:00.000', '2026-12-07 13:00:00.000'),
  ('6b000000-0000-4000-8000-000000000003', '39000000-0000-4000-8000-000000000015', 'Empty Draft Chat', '2026-12-06 06:00:00.000', '2026-12-07 12:00:00.000'),
  ('6b000000-0000-4000-8000-000000000004', '39000000-0000-4000-8000-000000000015', 'Meal Prep Notes', '2026-12-05 09:00:00.000', '2026-12-07 11:00:00.000'),
  ('6b000000-0000-4000-8000-000000000005', '39000000-0000-4000-8000-000000000015', 'Sleep Habits', '2026-12-04 09:00:00.000', '2026-12-07 10:00:00.000'),
  ('6b000000-0000-4000-8000-000000000006', '39000000-0000-4000-8000-000000000015', 'Oldest Archived Chat', '2026-12-01 09:00:00.000', '2026-12-01 09:00:00.000');

INSERT INTO "AssistantMessage" ("id", "conversationId", "role", "content", "createdAt") VALUES
  ('6b100000-0000-4000-8000-000000000001', '6b000000-0000-4000-8000-000000000001', 'USER'::"AssistantMessageRole", 'How do I stay consistent?', '2026-12-07 13:50:00.000'),
  ('6b100000-0000-4000-8000-000000000002', '6b000000-0000-4000-8000-000000000001', 'ASSISTANT'::"AssistantMessageRole", 'Start with a 10-minute baseline habit.', '2026-12-07 13:51:00.000'),
  ('6b100000-0000-4000-8000-000000000003', '6b000000-0000-4000-8000-000000000001', 'USER'::"AssistantMessageRole", 'Can I add short walks?', '2026-12-07 13:59:00.000'),
  ('6b100000-0000-4000-8000-000000000004', '6b000000-0000-4000-8000-000000000001', 'ASSISTANT'::"AssistantMessageRole", 'Yes, two 10-minute walks work great.', '2026-12-07 14:00:00.000'),
  ('6b100000-0000-4000-8000-000000000005', '6b000000-0000-4000-8000-000000000002', 'USER'::"AssistantMessageRole", 'Only user message so far', '2026-12-07 13:00:00.000'),
  ('6b100000-0000-4000-8000-000000000006', '6b000000-0000-4000-8000-000000000004', 'ASSISTANT'::"AssistantMessageRole", 'Prep veggies on Sunday.', '2026-12-07 11:00:00.000'),
  ('6b100000-0000-4000-8000-000000000007', '6b000000-0000-4000-8000-000000000005', 'ASSISTANT'::"AssistantMessageRole", 'Aim for a consistent bedtime.', '2026-12-07 10:00:00.000'),
  ('6b100000-0000-4000-8000-000000000008', '6b000000-0000-4000-8000-000000000006', 'ASSISTANT'::"AssistantMessageRole", 'Should be excluded by take 5.', '2026-12-01 09:00:00.000');

INSERT INTO "MealTemplate" (
  "id", "slug", "name", "description", "mealType", "calories", "proteinG", "carbsG", "fatG", "fiberG",
  "prepTimeMin", "servings", "goalTags", "dietTags", "cuisineTags", "ingredients", "steps",
  "imageUrl", "youtubeSearchQuery", "videoUrls", "source", "isActive", "createdAt", "updatedAt"
) VALUES
  (
    '6b200000-0000-4000-8000-000000000001',
    '6b-lunch-chicken',
    'Grilled Chicken Quinoa Bowl',
    'High-protein low-calorie lunch bowl.',
    'LUNCH'::"MealType",
    420,
    40.00,
    34.00,
    12.00,
    6.00,
    15,
    1,
    ARRAY['high-protein', 'low-calorie']::TEXT[],
    ARRAY['gluten-free']::TEXT[],
    ARRAY['mediterranean']::TEXT[],
    '["4 oz grilled chicken","1 cup cooked quinoa","2 cups romaine"]'::jsonb,
    '["Grill chicken","Assemble bowl with quinoa and romaine"]'::jsonb,
    'https://images.example.com/chicken-quinoa.jpg',
    'grilled chicken quinoa bowl recipe',
    ARRAY['https://www.youtube.com/watch?v=example1']::TEXT[],
    'CURATED'::"MealTemplateSource",
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-01 00:00:00.000'
  ),
  (
    '6b200000-0000-4000-8000-000000000002',
    '6b-lunch-veggie',
    'Chickpea Spinach Salad',
    'Quick vegetarian protein salad.',
    'LUNCH'::"MealType",
    390,
    24.00,
    42.00,
    11.00,
    9.00,
    12,
    1,
    ARRAY['high-protein', 'low-calorie']::TEXT[],
    ARRAY['vegetarian']::TEXT[],
    ARRAY['mediterranean']::TEXT[],
    '["1 cup chickpeas","2 cups spinach","1 tbsp olive oil"]'::jsonb,
    '["Rinse chickpeas","Toss with spinach and olive oil"]'::jsonb,
    'https://images.example.com/chickpea-spinach.jpg',
    NULL,
    ARRAY[]::TEXT[],
    'CURATED'::"MealTemplateSource",
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-01 00:00:00.000'
  ),
  (
    '6b200000-0000-4000-8000-000000000003',
    '6b-lunch-inactive',
    'Archived Chicken Wrap',
    'Inactive template that must never appear.',
    'LUNCH'::"MealType",
    350,
    38.00,
    28.00,
    8.00,
    4.00,
    10,
    1,
    ARRAY['low-calorie', 'high-protein']::TEXT[],
    ARRAY['vegetarian']::TEXT[],
    ARRAY[]::TEXT[],
    '["chicken","wrap"]'::jsonb,
    '["Wrap it"]'::jsonb,
    NULL,
    NULL,
    ARRAY[]::TEXT[],
    'CURATED'::"MealTemplateSource",
    false,
    '2026-12-01 00:00:00.000',
    '2026-12-01 00:00:00.000'
  ),
  (
    '6b200000-0000-4000-8000-000000000004',
    '6b-dinner-salmon',
    'Baked Salmon Plate',
    'Simple balanced dinner.',
    'DINNER'::"MealType",
    520,
    38.00,
    36.00,
    22.00,
    5.00,
    20,
    1,
    ARRAY['high-protein']::TEXT[],
    ARRAY['gluten-free']::TEXT[],
    ARRAY[]::TEXT[],
    '["5 oz salmon fillet","1 cup steamed broccoli"]'::jsonb,
    '["Bake salmon at 400F for 15 min","Serve with broccoli"]'::jsonb,
    NULL,
    'baked salmon dinner recipe',
    ARRAY[]::TEXT[],
    'CURATED'::"MealTemplateSource",
    true,
    '2026-12-01 00:00:00.000',
    '2026-12-01 00:00:00.000'
  );

-- Phase 7 notification fixtures: isolated users p7_1 and p7_optout (strictly invisible to 01-374).
INSERT INTO "User" (
  "id", "email", "username", "displayName", "onboardingCompleted",
  "deactivatedAt", "createdAt", "updatedAt", "passwordHash", "role"
) VALUES
  (
    '39000000-0000-4000-8000-000000000016',
    'p7_1@seed.steadyai.test',
    'seed_p7_1',
    'Seed Phase 7 User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  ),
  (
    '39000000-0000-4000-8000-000000000017',
    'p7_optout@seed.steadyai.test',
    'seed_p7_optout',
    'Seed Phase 7 OptOut User',
    true,
    NULL,
    '2026-12-01 00:00:00.000',
    '2026-12-06 00:00:00.000',
    '1cc7d7e14080ed46716f7414b57c0a36:d4a6c5e182489ff2e3ad7baf8b315cfff547a23d95d74bb6b7cf1aa4b9816f42cb8d84f80e07484af67763a2e12d578a934fe8a4fd0062b7f4d0381ef5ae27e1',
    'MEMBER'::"UserRole"
  );

INSERT INTO "Workspace" ("id", "name", "ownerId", "createdAt", "updatedAt") VALUES
  ('ws-p7-1', 'Seed Phase 7 User''s Personal Space', '39000000-0000-4000-8000-000000000016', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000'),
  ('ws-p7-optout', 'Seed Phase 7 OptOut''s Personal Space', '39000000-0000-4000-8000-000000000017', '2026-12-01 00:00:00.000', '2026-12-07 00:00:00.000');

INSERT INTO "WorkspaceMember" ("id", "workspaceId", "userId", "role", "createdAt") VALUES
  ('wsm-p7-1', 'ws-p7-1', '39000000-0000-4000-8000-000000000016', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000'),
  ('wsm-p7-optout', 'ws-p7-optout', '39000000-0000-4000-8000-000000000017', 'MEMBER'::"UserRole", '2026-12-01 00:00:00.000');

INSERT INTO "UserNotificationSettings" (
  "id", "userId", "dailyCheckInReminder", "weeklyReflection", "communityReplies",
  "emailNotifications", "pushNotifications", "challengeUpdates", "aiRecommendations",
  "timezone", "dailyReminderHourLocal", "weeklyReflectionDayLocal", "weeklyReflectionHourLocal",
  "communityReplyCooldownMinutes", "createdAt", "updatedAt"
) VALUES
  ('73000000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000016', true, true, true, true, false, true, true, 'UTC', 1, 1, 1, 30, '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000'),
  ('73000000-0000-4000-8000-000000000002', '39000000-0000-4000-8000-000000000017', false, false, false, true, false, true, true, 'UTC', 9, 1, 18, 30, '2026-12-01 00:00:00.000', '2026-12-01 00:00:00.000');

INSERT INTO "NotificationDispatchLog" (
  "id", "userId", "type", "status", "channel", "scheduledAtUtc", "dispatchedAtUtc", "dedupeKey", "payload", "createdAt", "updatedAt"
) VALUES
  ('74000000-0000-4000-8000-000000000001', '39000000-0000-4000-8000-000000000016', 'DAILY_CHECK_IN_REMINDER'::"NotificationType", 'SENT'::"NotificationDeliveryStatus", 'IN_APP', '2026-12-07 01:00:00.000', '2026-12-07 01:00:00.000', 'DAILY_CHECK_IN_REMINDER:39000000-0000-4000-8000-000000000016:2026-12-07', '{"kind":"daily-check-in","supportiveTone":true}'::jsonb, '2026-12-07 01:00:00.000', '2026-12-07 01:00:00.000');
