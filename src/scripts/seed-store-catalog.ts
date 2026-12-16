import { PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const StoreCategory = {
  NUTRITION: 'NUTRITION',
  HYDRATION: 'HYDRATION',
  FITNESS_EQUIPMENT: 'FITNESS_EQUIPMENT',
  WELLNESS_ESSENTIALS: 'WELLNESS_ESSENTIALS',
  HEALTHY_LIFESTYLE: 'HEALTHY_LIFESTYLE',
  RECOVERY_SELF_CARE: 'RECOVERY_SELF_CARE'
} as const;
type StoreCategory = typeof StoreCategory[keyof typeof StoreCategory];

const STORE_OWNER = {
  email: 'store-owner@steadyai.local',
  username: 'steadyai_store_owner',
  displayName: 'SteadyAI Store'
};

const STARTER_CATALOG: Array<{
  id: string;
  name: string;
  description: string;
  priceCents: number;
  currency: string;
  category?: StoreCategory;
  imageUrl?: string;
  benefits?: string[];
  materials?: string;
}> = [
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f001',
    name: 'Habit Reset Playbook',
    description: 'A structured 7-day reset protocol to recover after missed check-ins and rebuild consistency.',
    priceCents: 1500,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f002',
    name: '30-Day Momentum Challenge Pack',
    description: 'Daily micro-prompts and reflection checkpoints to sustain progress through a 30-day challenge.',
    priceCents: 2400,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f003',
    name: 'Weekly Reflection Journal',
    description: 'A guided template for identifying wins, friction, and one practical adjustment each week.',
    priceCents: 1200,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f004',
    name: '7-Day Meal Quickstart',
    description: 'Simple meal structure templates with clear portioning and low-friction planning steps.',
    priceCents: 1900,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f005',
    name: 'Budget Grocery Builder',
    description: 'Staple-focused grocery matrix with affordable swaps to maintain nutrition goals on a budget.',
    priceCents: 1700,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f006',
    name: 'High-Protein Recipe Starter',
    description: 'A practical recipe bank built around protein anchors and repeatable prep routines.',
    priceCents: 2100,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f007',
    name: '10-Minute Meal Prep System',
    description: 'Short prep workflows for users with limited time who still want structured nutrition.',
    priceCents: 1600,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f008',
    name: 'Beginner Strength at Home',
    description: 'A progression-based beginner routine with bodyweight and light-equipment options.',
    priceCents: 2900,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f009',
    name: 'Low-Impact Training Plan',
    description: 'Joint-friendly sessions designed for consistency without high-impact movement.',
    priceCents: 2600,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00a',
    name: '20-Minute Express Workouts',
    description: 'Short, repeatable sessions for busy schedules with clear weekly structure.',
    priceCents: 2200,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00b',
    name: 'Mobility and Recovery Protocol',
    description: 'A recovery-focused mobility sequence to reduce stiffness and support training readiness.',
    priceCents: 1800,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00c',
    name: 'Community Starter Prompts',
    description: 'Post templates for wins, questions, and check-ins that encourage meaningful engagement.',
    priceCents: 1200,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00d',
    name: 'Supportive Reply Playbook',
    description: 'A practical guide for writing non-judgmental, helpful responses in community threads.',
    priceCents: 1100,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00e',
    name: 'Challenge Facilitator Kit',
    description: 'Templates and cadence plans for running a consistent, low-friction group challenge.',
    priceCents: 2700,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f00f',
    name: 'Check-In Accountability Toolkit',
    description: 'Daily check-in scripts and routines to keep participation steady through the week.',
    priceCents: 1400,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f010',
    name: 'Personal Plan Review Credit',
    description: 'One asynchronous review cycle with action-focused feedback on your weekly plan.',
    priceCents: 4900,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f011',
    name: 'Monthly Progress Report Export',
    description: 'A structured monthly report template for adherence, trends, and next-step planning.',
    priceCents: 2500,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f012',
    name: 'Notion Habit Dashboard',
    description: 'A ready-to-use Notion template for check-ins, reflection, and routine tracking.',
    priceCents: 1800,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f013',
    name: 'Sheets Nutrition Tracker',
    description: 'A lightweight spreadsheet system for meal logging, macro trends, and weekly review.',
    priceCents: 1300,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f014',
    name: 'Weekly Planning Bundle',
    description: 'Combined planning templates for workouts, meals, check-ins, and reflection in one flow.',
    priceCents: 3200,
    currency: 'USD'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f015',
    name: 'Everyday Insulated Bottle',
    description: 'A reusable stainless-steel bottle to make hydration easy at home, work, or on the move.',
    priceCents: 2800,
    currency: 'USD',
    category: StoreCategory.HYDRATION,
    imageUrl: 'https://images.unsplash.com/photo-1602143407151-7111542de6e8?auto=format&fit=crop&w=960&q=85',
    benefits: ['Insulated for daily use', 'Reusable and easy to carry', 'Supports a hydration routine'],
    materials: 'Stainless steel; BPA-free lid'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f016',
    name: 'Natural Cork Yoga Mat',
    description: 'A supportive, easy-to-clean mat for stretching, yoga, and mindful movement at home.',
    priceCents: 5800,
    currency: 'USD',
    category: StoreCategory.FITNESS_EQUIPMENT,
    imageUrl: 'https://images.unsplash.com/photo-1592432678016-e910b452f9a2?auto=format&fit=crop&w=960&q=85',
    benefits: ['Cushioned support for movement', 'Suitable for home practice', 'Made for everyday sessions'],
    materials: 'Natural cork surface; non-slip backing'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f017',
    name: 'Recovery Foam Roller',
    description: 'A textured roller for a simple self-massage routine before or after a workout.',
    priceCents: 3400,
    currency: 'USD',
    category: StoreCategory.RECOVERY_SELF_CARE,
    imageUrl: 'https://images.unsplash.com/photo-1599058945522-28d584b6f0ff?auto=format&fit=crop&w=960&q=85',
    benefits: ['Compact recovery tool', 'Textured surface for self-massage', 'Easy to use at home'],
    materials: 'High-density EVA foam'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f018',
    name: 'Glass Meal Prep Set',
    description: 'Reusable glass containers to make balanced meals and weekday planning more convenient.',
    priceCents: 4200,
    currency: 'USD',
    category: StoreCategory.NUTRITION,
    imageUrl: 'https://images.unsplash.com/photo-1547592180-85f173990554?auto=format&fit=crop&w=960&q=85',
    benefits: ['Supports practical meal prep', 'Reusable containers for weekly planning', 'Easy to portion and pack'],
    materials: 'Borosilicate glass; BPA-free lids'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f019',
    name: 'Calm Evening Journal',
    description: 'A guided paper journal with gentle prompts for winding down and reflecting on the day.',
    priceCents: 2400,
    currency: 'USD',
    category: StoreCategory.WELLNESS_ESSENTIALS,
    imageUrl: 'https://images.unsplash.com/photo-1517842645767-c639042777db?auto=format&fit=crop&w=960&q=85',
    benefits: ['Encourages a short reflection practice', 'Undated pages for flexible use', 'Gentle prompts for evening routines'],
    materials: 'Recycled paper; linen-style cover'
  }
];

async function main(): Promise<void> {
  let owner = await prisma.user.findUnique({ where: { email: STORE_OWNER.email }, select: { id: true } });
  if (!owner) {
    owner = await prisma.user.create({
      data: {
      email: STORE_OWNER.email,
      username: STORE_OWNER.username,
      displayName: STORE_OWNER.displayName,
      onboardingCompleted: true
      },
      select: { id: true }
    });
  }

  let created = 0;
  for (const [index, product] of STARTER_CATALOG.entries()) {
    const category = product.category ?? inferCategory(product.name);
    const imageUrl = product.imageUrl ?? imageFor(category);
    const benefits = product.benefits ?? ['Practical wellness support', 'Designed for everyday routines', 'Flexible to fit your lifestyle'];
    const existing = await prisma.product.findUnique({ where: { id: product.id } });
    if (existing) {
      if (existing.creatorId === owner.id) {
        await prisma.product.update({
          where: { id: existing.id },
          data: {
            category: existing.imageUrl ? existing.category : category,
            imageUrl: existing.imageUrl ?? imageUrl,
            imageGallery: existing.imageGallery.length ? existing.imageGallery : [imageUrl],
            rating: existing.reviewCount > 0 ? existing.rating : 4.6 + (index % 4) * 0.1,
            reviewCount: existing.reviewCount || 36 + index * 17,
            benefits: existing.benefits.length ? existing.benefits : benefits,
            materials: existing.materials ?? product.materials ?? (category === StoreCategory.FITNESS_EQUIPMENT ? 'Durable materials for regular home use' : 'Digital wellness resource'),
            isFeatured: existing.isFeatured || index < 3,
            isNewArrival: existing.isNewArrival || index >= 14
          }
        });
      }
      continue;
    }
    await prisma.product.create({
      data: {
        id: product.id,
        creatorId: owner.id,
        name: product.name,
        description: product.description,
        priceCents: product.priceCents,
        currency: product.currency,
        category,
        imageUrl,
        imageGallery: [imageUrl],
        rating: 4.6 + (index % 4) * 0.1,
        reviewCount: 36 + index * 17,
        benefits,
        materials: product.materials ?? (category === StoreCategory.FITNESS_EQUIPMENT ? 'Durable materials for regular home use' : 'Digital wellness resource'),
        isFeatured: index < 3,
        isNewArrival: index >= 14,
        isActive: true
      }
    });
    created += 1;
  }

  console.log(`Added ${created} sample store products; existing products were preserved.`);
}

function inferCategory(name: string): StoreCategory {
  const value = name.toLowerCase();
  if (value.includes('bottle') || value.includes('water')) return StoreCategory.HYDRATION;
  if (value.includes('meal') || value.includes('nutrition') || value.includes('grocery') || value.includes('recipe')) return StoreCategory.NUTRITION;
  if (value.includes('strength') || value.includes('workout') || value.includes('training')) return StoreCategory.FITNESS_EQUIPMENT;
  if (value.includes('recovery') || value.includes('mobility')) return StoreCategory.RECOVERY_SELF_CARE;
  if (value.includes('journal') || value.includes('reflection') || value.includes('calm')) return StoreCategory.WELLNESS_ESSENTIALS;
  return StoreCategory.HEALTHY_LIFESTYLE;
}

function imageFor(category: StoreCategory): string {
  const images: Record<StoreCategory, string> = {
    NUTRITION: 'https://images.unsplash.com/photo-1490645935967-10de6ba17061?auto=format&fit=crop&w=960&q=85',
    HYDRATION: 'https://images.unsplash.com/photo-1602143407151-7111542de6e8?auto=format&fit=crop&w=960&q=85',
    FITNESS_EQUIPMENT: 'https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=960&q=85',
    WELLNESS_ESSENTIALS: 'https://images.unsplash.com/photo-1517842645767-c639042777db?auto=format&fit=crop&w=960&q=85',
    HEALTHY_LIFESTYLE: 'https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=960&q=85',
    RECOVERY_SELF_CARE: 'https://images.unsplash.com/photo-1599058945522-28d584b6f0ff?auto=format&fit=crop&w=960&q=85'
  };
  return images[category];
}

void main()
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(async () => {
    await prisma.$disconnect();
  });

