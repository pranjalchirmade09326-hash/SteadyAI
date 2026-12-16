ALTER TABLE "User"
ADD COLUMN IF NOT EXISTS "avatarUrl" TEXT,
ADD COLUMN IF NOT EXISTS "age" INTEGER,
ADD COLUMN IF NOT EXISTS "activityLevel" TEXT,
ADD COLUMN IF NOT EXISTS "wellnessInterests" TEXT[] NOT NULL DEFAULT ARRAY[]::TEXT[],
ADD COLUMN IF NOT EXISTS "shareHealthData" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "personalizedRecommendations" BOOLEAN NOT NULL DEFAULT true,
ADD COLUMN IF NOT EXISTS "deactivatedAt" TIMESTAMP(3);

ALTER TABLE "UserNotificationSettings"
ADD COLUMN IF NOT EXISTS "emailNotifications" BOOLEAN NOT NULL DEFAULT true,
ADD COLUMN IF NOT EXISTS "pushNotifications" BOOLEAN NOT NULL DEFAULT false,
ADD COLUMN IF NOT EXISTS "challengeUpdates" BOOLEAN NOT NULL DEFAULT true,
ADD COLUMN IF NOT EXISTS "aiRecommendations" BOOLEAN NOT NULL DEFAULT true;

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

UPDATE "Product"
SET "materials" = "ingredientsOrMaterials"
WHERE "materials" IS NULL AND "ingredientsOrMaterials" IS NOT NULL;

ALTER TABLE "Product"
ALTER COLUMN "rating" TYPE DOUBLE PRECISION USING "rating"::DOUBLE PRECISION,
ALTER COLUMN "reviewCount" SET DEFAULT 0;

ALTER TABLE "Purchase"
ADD COLUMN IF NOT EXISTS "orderId" UUID,
ADD COLUMN IF NOT EXISTS "customerName" TEXT,
ADD COLUMN IF NOT EXISTS "customerEmail" TEXT,
ADD COLUMN IF NOT EXISTS "deliveryAddress" TEXT,
ADD COLUMN IF NOT EXISTS "deliveryCity" TEXT,
ADD COLUMN IF NOT EXISTS "deliveryPostalCode" TEXT,
ADD COLUMN IF NOT EXISTS "deliveryCountry" TEXT;

UPDATE "Purchase"
SET "orderId" = "id"
WHERE "orderId" IS NULL;

ALTER TABLE "Purchase"
ALTER COLUMN "orderId" SET NOT NULL;

CREATE TABLE IF NOT EXISTS "CartItem" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "productId" UUID NOT NULL,
    "quantity" INTEGER NOT NULL DEFAULT 1,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    "updatedAt" TIMESTAMP(3) NOT NULL,
    CONSTRAINT "CartItem_pkey" PRIMARY KEY ("id")
);

CREATE UNIQUE INDEX IF NOT EXISTS "CartItem_userId_productId_key" ON "CartItem"("userId", "productId");
CREATE INDEX IF NOT EXISTS "CartItem_userId_idx" ON "CartItem"("userId");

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

DO $$
BEGIN
    CREATE TYPE "StoreOrderStatus" AS ENUM ('CONFIRMED', 'PROCESSING', 'SHIPPED', 'DELIVERED', 'CANCELLED');
EXCEPTION
    WHEN duplicate_object THEN NULL;
END $$;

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

CREATE TABLE IF NOT EXISTS "WishlistItem" (
    "id" UUID NOT NULL,
    "userId" UUID NOT NULL,
    "productId" UUID NOT NULL,
    "createdAt" TIMESTAMP(3) NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT "WishlistItem_pkey" PRIMARY KEY ("id")
);

CREATE UNIQUE INDEX IF NOT EXISTS "StoreOrder_orderNumber_key" ON "StoreOrder"("orderNumber");
CREATE INDEX IF NOT EXISTS "StoreOrder_userId_createdAt_idx" ON "StoreOrder"("userId", "createdAt");
CREATE INDEX IF NOT EXISTS "StoreOrderItem_orderId_idx" ON "StoreOrderItem"("orderId");
CREATE UNIQUE INDEX IF NOT EXISTS "WishlistItem_userId_productId_key" ON "WishlistItem"("userId", "productId");
CREATE INDEX IF NOT EXISTS "WishlistItem_userId_idx" ON "WishlistItem"("userId");
CREATE INDEX IF NOT EXISTS "Purchase_buyerId_orderId_idx" ON "Purchase"("buyerId", "orderId");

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
