"""origin_main_catchup

Revision ID: 0002_origin_main_catchup
Revises: 0001_baseline
Create Date: 2026-12-19 16:15:00.000000

"""

from __future__ import annotations

from collections.abc import Sequence

from alembic import op

revision: str = "0002_origin_main_catchup"
down_revision: str | Sequence[str] | None = "0001_baseline"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 20261211100000_add_daily_wellness_checkins
    op.execute(
        """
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
        """
    )
    op.execute(
        """
        UPDATE "DailyWellnessCheckIn"
        SET "entryDate" = "checkInDate"
        WHERE "entryDate" IS NULL;
        """
    )
    op.execute(
        """
        ALTER TABLE "DailyWellnessCheckIn"
        ALTER COLUMN "entryDate" SET NOT NULL,
        ALTER COLUMN "habits" SET DEFAULT '{}'::JSONB;
        """
    )
    op.execute(
        """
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
        """
    )
    op.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_entryDate_key" '
        'ON "DailyWellnessCheckIn"("userId", "entryDate");'
    )
    op.execute(
        'CREATE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_entryDate_idx" '
        'ON "DailyWellnessCheckIn"("userId", "entryDate");'
    )
    op.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_checkInDate_key" '
        'ON "DailyWellnessCheckIn"("userId", "checkInDate");'
    )
    op.execute(
        'CREATE INDEX IF NOT EXISTS "DailyWellnessCheckIn_userId_checkInDate_idx" '
        'ON "DailyWellnessCheckIn"("userId", "checkInDate");'
    )

    # 20261211103000_add_challenge_catalog_metadata
    op.execute(
        """
        ALTER TABLE "Challenge"
        ADD COLUMN IF NOT EXISTS "category" TEXT NOT NULL DEFAULT 'Daily Consistency',
        ADD COLUMN IF NOT EXISTS "difficulty" TEXT NOT NULL DEFAULT 'Beginner',
        ADD COLUMN IF NOT EXISTS "durationDays" INTEGER NOT NULL DEFAULT 30,
        ADD COLUMN IF NOT EXISTS "reward" TEXT,
        ADD COLUMN IF NOT EXISTS "dailyTasks" JSONB,
        ADD COLUMN IF NOT EXISTS "rewardBadge" TEXT,
        ADD COLUMN IF NOT EXISTS "rewardPoints" INTEGER NOT NULL DEFAULT 150,
        ADD COLUMN IF NOT EXISTS "imageUrl" TEXT;
        """
    )
    op.execute(
        """
        UPDATE "Challenge"
        SET "reward" = "rewardBadge"
        WHERE "reward" IS NULL AND "rewardBadge" IS NOT NULL;
        """
    )
    op.execute(
        """
        ALTER TABLE "ChallengeCheckIn"
        ADD COLUMN IF NOT EXISTS "completedTaskIds" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "note" TEXT;
        """
    )

    # 20261211110000_add_settings_and_store_support
    op.execute(
        """
        ALTER TABLE "User"
        ADD COLUMN IF NOT EXISTS "avatarUrl" TEXT,
        ADD COLUMN IF NOT EXISTS "age" INTEGER,
        ADD COLUMN IF NOT EXISTS "activityLevel" TEXT,
        ADD COLUMN IF NOT EXISTS "wellnessInterests" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "shareHealthData" BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS "personalizedRecommendations" BOOLEAN NOT NULL DEFAULT true,
        ADD COLUMN IF NOT EXISTS "deactivatedAt" TIMESTAMP(3);
        """
    )
    op.execute(
        """
        ALTER TABLE "UserNotificationSettings"
        ADD COLUMN IF NOT EXISTS "emailNotifications" BOOLEAN NOT NULL DEFAULT true,
        ADD COLUMN IF NOT EXISTS "pushNotifications" BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS "challengeUpdates" BOOLEAN NOT NULL DEFAULT true,
        ADD COLUMN IF NOT EXISTS "aiRecommendations" BOOLEAN NOT NULL DEFAULT true;
        """
    )
    op.execute(
        """
        ALTER TABLE "Product"
        ADD COLUMN IF NOT EXISTS "category" TEXT NOT NULL DEFAULT 'Wellness Essentials',
        ADD COLUMN IF NOT EXISTS "imageUrl" TEXT,
        ADD COLUMN IF NOT EXISTS "imageGallery" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "rating" DOUBLE PRECISION NOT NULL DEFAULT 4.8,
        ADD COLUMN IF NOT EXISTS "reviewCount" INTEGER NOT NULL DEFAULT 0,
        ADD COLUMN IF NOT EXISTS "benefits" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "materials" TEXT,
        ADD COLUMN IF NOT EXISTS "isFeatured" BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS "isNewArrival" BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS "ingredientsOrMaterials" TEXT,
        ADD COLUMN IF NOT EXISTS "galleryUrls" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "shortDescription" TEXT,
        ADD COLUMN IF NOT EXISTS "stockCount" INTEGER NOT NULL DEFAULT 50,
        ADD COLUMN IF NOT EXISTS "isPopular" BOOLEAN NOT NULL DEFAULT false,
        ADD COLUMN IF NOT EXISTS "isRecommended" BOOLEAN NOT NULL DEFAULT false;
        """
    )
    op.execute(
        """
        UPDATE "Product"
        SET "materials" = "ingredientsOrMaterials"
        WHERE "materials" IS NULL AND "ingredientsOrMaterials" IS NOT NULL;
        """
    )
    op.execute(
        """
        ALTER TABLE "Product"
        ALTER COLUMN "rating" TYPE DOUBLE PRECISION USING "rating"::DOUBLE PRECISION,
        ALTER COLUMN "reviewCount" SET DEFAULT 0;
        """
    )
    op.execute(
        """
        ALTER TABLE "Purchase"
        ADD COLUMN IF NOT EXISTS "orderId" UUID,
        ADD COLUMN IF NOT EXISTS "customerName" TEXT,
        ADD COLUMN IF NOT EXISTS "customerEmail" TEXT,
        ADD COLUMN IF NOT EXISTS "deliveryAddress" TEXT,
        ADD COLUMN IF NOT EXISTS "deliveryCity" TEXT,
        ADD COLUMN IF NOT EXISTS "deliveryPostalCode" TEXT,
        ADD COLUMN IF NOT EXISTS "deliveryCountry" TEXT;
        """
    )
    op.execute(
        """
        UPDATE "Purchase"
        SET "orderId" = "id"
        WHERE "orderId" IS NULL;
        """
    )
    op.execute('ALTER TABLE "Purchase" ALTER COLUMN "orderId" SET NOT NULL;')

    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "CartItem" (
            "id" UUID NOT NULL,
            "userId" UUID NOT NULL,
            "productId" UUID NOT NULL,
            "quantity" INTEGER NOT NULL DEFAULT 1,
            "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updatedAt" TIMESTAMP(3) NOT NULL,
            CONSTRAINT "CartItem_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute('CREATE UNIQUE INDEX IF NOT EXISTS "CartItem_userId_productId_key" ON "CartItem"("userId", "productId");')
    op.execute('CREATE INDEX IF NOT EXISTS "CartItem_userId_idx" ON "CartItem"("userId");')
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'CartItem_userId_fkey' AND conrelid = '"CartItem"'::regclass) THEN
                ALTER TABLE "CartItem" ADD CONSTRAINT "CartItem_userId_fkey"
                FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'CartItem_productId_fkey' AND conrelid = '"CartItem"'::regclass) THEN
                ALTER TABLE "CartItem" ADD CONSTRAINT "CartItem_productId_fkey"
                FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
        END $$;
        """
    )

    op.execute(
        """
        DO $$
        BEGIN
            CREATE TYPE "StoreOrderStatus" AS ENUM ('CONFIRMED', 'PROCESSING', 'SHIPPED', 'DELIVERED', 'CANCELLED');
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "StoreOrder" (
            "id" UUID NOT NULL,
            "userId" UUID NOT NULL,
            "orderNumber" TEXT NOT NULL,
            "status" "StoreOrderStatus" NOT NULL DEFAULT 'CONFIRMED',
            "subtotalCents" INTEGER NOT NULL,
            "shippingCents" INTEGER NOT NULL DEFAULT 0,
            "totalCents" INTEGER NOT NULL,
            "currency" TEXT NOT NULL DEFAULT 'USD',
            "customerName" TEXT NOT NULL,
            "customerEmail" TEXT NOT NULL,
            "customerPhone" TEXT,
            "shippingAddress" TEXT NOT NULL,
            "city" TEXT NOT NULL,
            "state" TEXT NOT NULL,
            "postalCode" TEXT NOT NULL,
            "country" TEXT NOT NULL DEFAULT 'United States',
            "paymentMethodLabel" TEXT NOT NULL DEFAULT 'Demo Checkout (No Charge)',
            "isDemoOrder" BOOLEAN NOT NULL DEFAULT true,
            "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updatedAt" TIMESTAMP(3) NOT NULL,
            CONSTRAINT "StoreOrder_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "StoreOrderItem" (
            "id" UUID NOT NULL,
            "orderId" UUID NOT NULL,
            "productId" UUID NOT NULL,
            "productName" TEXT NOT NULL,
            "productImageUrl" TEXT,
            "unitPriceCents" INTEGER NOT NULL,
            "quantity" INTEGER NOT NULL,
            "totalCents" INTEGER NOT NULL,
            CONSTRAINT "StoreOrderItem_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "WishlistItem" (
            "id" UUID NOT NULL,
            "userId" UUID NOT NULL,
            "productId" UUID NOT NULL,
            "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT "WishlistItem_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute('CREATE UNIQUE INDEX IF NOT EXISTS "StoreOrder_orderNumber_key" ON "StoreOrder"("orderNumber");')
    op.execute('CREATE INDEX IF NOT EXISTS "StoreOrder_userId_createdAt_idx" ON "StoreOrder"("userId", "createdAt");')
    op.execute('CREATE INDEX IF NOT EXISTS "StoreOrderItem_orderId_idx" ON "StoreOrderItem"("orderId");')
    op.execute(
        'CREATE UNIQUE INDEX IF NOT EXISTS "WishlistItem_userId_productId_key" ON "WishlistItem"("userId", "productId");'
    )
    op.execute('CREATE INDEX IF NOT EXISTS "WishlistItem_userId_idx" ON "WishlistItem"("userId");')
    op.execute('CREATE INDEX IF NOT EXISTS "Purchase_buyerId_orderId_idx" ON "Purchase"("buyerId", "orderId");')
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'StoreOrder_userId_fkey' AND conrelid = '"StoreOrder"'::regclass) THEN
                ALTER TABLE "StoreOrder" ADD CONSTRAINT "StoreOrder_userId_fkey"
                FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'StoreOrderItem_orderId_fkey' AND conrelid = '"StoreOrderItem"'::regclass) THEN
                ALTER TABLE "StoreOrderItem" ADD CONSTRAINT "StoreOrderItem_orderId_fkey"
                FOREIGN KEY ("orderId") REFERENCES "StoreOrder"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'StoreOrderItem_productId_fkey' AND conrelid = '"StoreOrderItem"'::regclass) THEN
                ALTER TABLE "StoreOrderItem" ADD CONSTRAINT "StoreOrderItem_productId_fkey"
                FOREIGN KEY ("productId") REFERENCES "Product"("id") ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'WishlistItem_userId_fkey' AND conrelid = '"WishlistItem"'::regclass) THEN
                ALTER TABLE "WishlistItem" ADD CONSTRAINT "WishlistItem_userId_fkey"
                FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'WishlistItem_productId_fkey' AND conrelid = '"WishlistItem"'::regclass) THEN
                ALTER TABLE "WishlistItem" ADD CONSTRAINT "WishlistItem_productId_fkey"
                FOREIGN KEY ("productId") REFERENCES "Product"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
        END $$;
        """
    )

    # 20261211120000_add_assistant_conversations
    op.execute(
        """
        DO $$
        BEGIN
            CREATE TYPE "AssistantMessageRole" AS ENUM ('USER', 'ASSISTANT');
        EXCEPTION
            WHEN duplicate_object THEN NULL;
        END $$;
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "AssistantConversation" (
            "id" UUID NOT NULL,
            "userId" UUID NOT NULL,
            "title" TEXT NOT NULL DEFAULT 'New wellness chat',
            "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
            "updatedAt" TIMESTAMP(3) NOT NULL,
            CONSTRAINT "AssistantConversation_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute(
        """
        CREATE TABLE IF NOT EXISTS "AssistantMessage" (
            "id" UUID NOT NULL,
            "conversationId" UUID NOT NULL,
            "role" "AssistantMessageRole" NOT NULL,
            "content" TEXT NOT NULL,
            "routedTo" TEXT,
            "intent" TEXT,
            "metadata" JSONB,
            "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
            CONSTRAINT "AssistantMessage_pkey" PRIMARY KEY ("id")
        );
        """
    )
    op.execute(
        'CREATE INDEX IF NOT EXISTS "AssistantConversation_userId_updatedAt_idx" '
        'ON "AssistantConversation"("userId", "updatedAt");'
    )
    op.execute(
        'CREATE INDEX IF NOT EXISTS "AssistantMessage_conversationId_createdAt_idx" '
        'ON "AssistantMessage"("conversationId", "createdAt");'
    )
    op.execute(
        """
        DO $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'AssistantConversation_userId_fkey' AND conrelid = '"AssistantConversation"'::regclass) THEN
                ALTER TABLE "AssistantConversation" ADD CONSTRAINT "AssistantConversation_userId_fkey"
                FOREIGN KEY ("userId") REFERENCES "User"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
            IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'AssistantMessage_conversationId_fkey' AND conrelid = '"AssistantMessage"'::regclass) THEN
                ALTER TABLE "AssistantMessage" ADD CONSTRAINT "AssistantMessage_conversationId_fkey"
                FOREIGN KEY ("conversationId") REFERENCES "AssistantConversation"("id") ON DELETE CASCADE ON UPDATE CASCADE;
            END IF;
        END $$;
        """
    )

    # 20261211130000_set_push_notification_default
    op.execute('ALTER TABLE "UserNotificationSettings" ALTER COLUMN "pushNotifications" SET DEFAULT false;')

    # 20261211140000_backfill_store_product_gallery
    op.execute(
        """
        UPDATE "Product"
        SET "imageGallery" = "galleryUrls"
        WHERE cardinality("imageGallery") = 0
          AND cardinality("galleryUrls") > 0;
        """
    )

    # 20261211150000_add_user_wellness_preferences
    op.execute(
        """
        ALTER TABLE "User"
        ADD COLUMN IF NOT EXISTS "appearanceSettings" JSONB,
        ADD COLUMN IF NOT EXISTS "bio" TEXT,
        ADD COLUMN IF NOT EXISTS "fitnessGoals" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "nutritionPreferences" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
        ADD COLUMN IF NOT EXISTS "privacySettings" JSONB,
        ADD COLUMN IF NOT EXISTS "securitySettings" JSONB;
        """
    )


def downgrade() -> None:
    op.execute(
        """
        ALTER TABLE "User"
        DROP COLUMN IF EXISTS "securitySettings",
        DROP COLUMN IF EXISTS "privacySettings",
        DROP COLUMN IF EXISTS "nutritionPreferences",
        DROP COLUMN IF EXISTS "fitnessGoals",
        DROP COLUMN IF EXISTS "bio",
        DROP COLUMN IF EXISTS "appearanceSettings";
        """
    )
    op.execute('DROP TABLE IF EXISTS "AssistantMessage";')
    op.execute('DROP TABLE IF EXISTS "AssistantConversation";')
    op.execute('DROP TYPE IF EXISTS "AssistantMessageRole";')
    op.execute('DROP TABLE IF EXISTS "WishlistItem";')
    op.execute('DROP TABLE IF EXISTS "StoreOrderItem";')
    op.execute('DROP TABLE IF EXISTS "StoreOrder";')
    op.execute('DROP TYPE IF EXISTS "StoreOrderStatus";')
    op.execute('DROP TABLE IF EXISTS "CartItem";')
    op.execute('DROP INDEX IF EXISTS "Purchase_buyerId_orderId_idx";')
    op.execute(
        """
        ALTER TABLE "Purchase"
        DROP COLUMN IF EXISTS "deliveryCountry",
        DROP COLUMN IF EXISTS "deliveryPostalCode",
        DROP COLUMN IF EXISTS "deliveryCity",
        DROP COLUMN IF EXISTS "deliveryAddress",
        DROP COLUMN IF EXISTS "customerEmail",
        DROP COLUMN IF EXISTS "customerName",
        DROP COLUMN IF EXISTS "orderId";
        """
    )
    op.execute(
        """
        ALTER TABLE "Product"
        DROP COLUMN IF EXISTS "isRecommended",
        DROP COLUMN IF EXISTS "isPopular",
        DROP COLUMN IF EXISTS "stockCount",
        DROP COLUMN IF EXISTS "shortDescription",
        DROP COLUMN IF EXISTS "galleryUrls",
        DROP COLUMN IF EXISTS "ingredientsOrMaterials",
        DROP COLUMN IF EXISTS "isNewArrival",
        DROP COLUMN IF EXISTS "isFeatured",
        DROP COLUMN IF EXISTS "materials",
        DROP COLUMN IF EXISTS "benefits",
        DROP COLUMN IF EXISTS "reviewCount",
        DROP COLUMN IF EXISTS "rating",
        DROP COLUMN IF EXISTS "imageGallery",
        DROP COLUMN IF EXISTS "imageUrl",
        DROP COLUMN IF EXISTS "category";
        """
    )
    op.execute(
        """
        ALTER TABLE "UserNotificationSettings"
        DROP COLUMN IF EXISTS "aiRecommendations",
        DROP COLUMN IF EXISTS "challengeUpdates",
        DROP COLUMN IF EXISTS "pushNotifications",
        DROP COLUMN IF EXISTS "emailNotifications";
        """
    )
    op.execute(
        """
        ALTER TABLE "User"
        DROP COLUMN IF EXISTS "deactivatedAt",
        DROP COLUMN IF EXISTS "personalizedRecommendations",
        DROP COLUMN IF EXISTS "shareHealthData",
        DROP COLUMN IF EXISTS "wellnessInterests",
        DROP COLUMN IF EXISTS "activityLevel",
        DROP COLUMN IF EXISTS "age",
        DROP COLUMN IF EXISTS "avatarUrl";
        """
    )
    op.execute(
        """
        ALTER TABLE "ChallengeCheckIn"
        DROP COLUMN IF EXISTS "note",
        DROP COLUMN IF EXISTS "completedTaskIds";
        """
    )
    op.execute(
        """
        ALTER TABLE "Challenge"
        DROP COLUMN IF EXISTS "imageUrl",
        DROP COLUMN IF EXISTS "rewardPoints",
        DROP COLUMN IF EXISTS "rewardBadge",
        DROP COLUMN IF EXISTS "dailyTasks",
        DROP COLUMN IF EXISTS "reward",
        DROP COLUMN IF EXISTS "durationDays",
        DROP COLUMN IF EXISTS "difficulty",
        DROP COLUMN IF EXISTS "category";
        """
    )
    op.execute('DROP TABLE IF EXISTS "DailyWellnessCheckIn";')
