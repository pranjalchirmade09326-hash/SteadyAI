CREATE TABLE IF NOT EXISTS "DailyWellnessCheckIn" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "checkInDate" DATE NOT NULL,
    "entryDate" DATE,
    "mood" TEXT NOT NULL,
    "habits" JSONB NOT NULL DEFAULT '{}'::JSONB,
    "waterIntakeMl" INTEGER NOT NULL DEFAULT 0,
    "physicalActivity" BOOLEAN NOT NULL DEFAULT false,
    "healthyEating" BOOLEAN NOT NULL DEFAULT false,
    "sleepQuality" BOOLEAN NOT NULL DEFAULT false,
    "mindfulness" BOOLEAN NOT NULL DEFAULT false,
    "consistency" "DailyParticipationStatus" NOT NULL,
    "reflection" VARCHAR(500),
    "reflectionPrompt" TEXT,
    "reflectionText" TEXT,
    "encouragement" TEXT,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,

    CONSTRAINT "DailyWellnessCheckIn_pkey" PRIMARY KEY ("id")
);

ALTER TABLE "DailyWellnessCheckIn"
ADD COLUMN IF NOT EXISTS "entryDate" DATE,
ADD COLUMN IF NOT EXISTS "waterIntakeMl" INTEGER NOT NULL DEFAULT 0,
ADD COLUMN IF NOT EXISTS "physicalActivity" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "healthyEating" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "sleepQuality" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "mindfulness" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "reflection" VARCHAR(500);

UPDATE "DailyWellnessCheckIn"
SET "entryDate" = "checkInDate"
WHERE "entryDate" IS NULL;

UPDATE "DailyWellnessCheckIn"
SET
    "waterIntakeMl" = CASE
        WHEN COALESCE("habits"->>'waterIntakeMl', "habits"->>'water') ~ '^[0-9]+$'
            THEN COALESCE("habits"->>'waterIntakeMl', "habits"->>'water')::INTEGER
        ELSE "waterIntakeMl"
    END,
    "physicalActivity" = "physicalActivity" OR lower(COALESCE("habits"->>'physicalActivity', "habits"->>'activity')) IN ('true', '1', 'yes'),
    "healthyEating" = "healthyEating" OR lower(COALESCE("habits"->>'healthyEating', "habits"->>'healthy_eating')) IN ('true', '1', 'yes'),
    "sleepQuality" = "sleepQuality" OR lower(COALESCE("habits"->>'sleepQuality', "habits"->>'sleep')) IN ('true', '1', 'yes'),
    "mindfulness" = "mindfulness" OR lower(COALESCE("habits"->>'mindfulness', "habits"->>'meditation')) IN ('true', '1', 'yes'),
    "reflection" = COALESCE("reflection", "reflectionText");

ALTER TABLE "DailyWellnessCheckIn"
ALTER COLUMN "entryDate" SET NOT NULL,
ALTER COLUMN "habits" SET DEFAULT '{}'::JSONB;

DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'DailyWellnessCheckIn_userId_fkey'
          AND conrelid = '"DailyWellnessCheckIn"'::regclass
    ) THEN
        ALTER TABLE "DailyWellnessCheckIn"
        ADD CONSTRAINT "DailyWellnessCheckIn_userId_fkey"
        FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
    END IF;
END $$;

CREATE UNIQUE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_entryDate_key"
ON "DailyWellnessCheckIn"("userId", "entryDate");
CREATE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_entryDate_idx"
ON "DailyWellnessCheckIn"("userId", "entryDate");
CREATE UNIQUE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_checkInDate_key"
ON "DailyWellnessCheckIn"("userId", "checkInDate");
CREATE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_checkInDate_idx"
ON "DailyWellnessCheckIn"("userId", "checkInDate");
