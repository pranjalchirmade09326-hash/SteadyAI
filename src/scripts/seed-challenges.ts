import { ChallengeStatus, PrismaClient } from '@prisma/client';

const prisma = new PrismaClient();
const ChallengeCategory = {
  FITNESS: 'FITNESS',
  NUTRITION: 'NUTRITION',
  HYDRATION: 'HYDRATION',
  MENTAL_WELLNESS: 'MENTAL_WELLNESS',
  DAILY_CONSISTENCY: 'DAILY_CONSISTENCY'
} as const;
const ChallengeDifficulty = {
  BEGINNER: 'BEGINNER',
  INTERMEDIATE: 'INTERMEDIATE',
  ADVANCED: 'ADVANCED'
} as const;
type ChallengeCategory = typeof ChallengeCategory[keyof typeof ChallengeCategory];
type ChallengeDifficulty = typeof ChallengeDifficulty[keyof typeof ChallengeDifficulty];

const sampleChallenges: Array<{
  id: string;
  title: string;
  description: string;
  dailyTaskDescription: string;
  category: ChallengeCategory;
  difficulty: ChallengeDifficulty;
  durationDays: number;
  reward: string;
  imageUrl: string;
}> = [
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f101',
    title: 'Move a Little More',
    description: 'Build a movement routine with short walks, mobility breaks, and activity that fits your day.',
    dailyTaskDescription: 'Choose a movement break that feels good for your body.',
    category: ChallengeCategory.FITNESS,
    difficulty: ChallengeDifficulty.BEGINNER,
    durationDays: 14,
    reward: 'A personal movement milestone',
    imageUrl: 'https://images.unsplash.com/photo-1517836357463-d25dfeac3438?auto=format&fit=crop&w=960&q=85'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f102',
    title: 'Colorful Plates',
    description: 'Explore balanced meals and add a little more variety to your plate, one meal at a time.',
    dailyTaskDescription: 'Add a fruit or vegetable to one meal today.',
    category: ChallengeCategory.NUTRITION,
    difficulty: ChallengeDifficulty.BEGINNER,
    durationDays: 21,
    reward: 'A simple meal-planning guide',
    imageUrl: 'https://images.unsplash.com/photo-1490645935967-10de6ba17061?auto=format&fit=crop&w=960&q=85'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f103',
    title: 'Pause for Water',
    description: 'Create a gentle hydration rhythm by pairing a glass of water with moments already in your day.',
    dailyTaskDescription: 'Take a hydration pause when it naturally fits your routine.',
    category: ChallengeCategory.HYDRATION,
    difficulty: ChallengeDifficulty.BEGINNER,
    durationDays: 7,
    reward: 'A reusable hydration tracker',
    imageUrl: 'https://images.unsplash.com/photo-1548839140-29a749e1cf4d?auto=format&fit=crop&w=960&q=85'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f104',
    title: 'A Moment to Reset',
    description: 'Make room for small moments of calm with breathing, a quiet walk, or a few lines of reflection.',
    dailyTaskDescription: 'Take two quiet minutes for a mindful pause.',
    category: ChallengeCategory.MENTAL_WELLNESS,
    difficulty: ChallengeDifficulty.BEGINNER,
    durationDays: 10,
    reward: 'A reflection prompt collection',
    imageUrl: 'https://images.unsplash.com/photo-1506126613408-eca07ce68773?auto=format&fit=crop&w=960&q=85'
  },
  {
    id: 'a6f31a95-0460-4627-98e0-8e6f20b2f105',
    title: 'Steady 30',
    description: 'Practice showing up in ways that work for you, with room for completed, partial, and rest days.',
    dailyTaskDescription: 'Choose one small action that supports your wellness today.',
    category: ChallengeCategory.DAILY_CONSISTENCY,
    difficulty: ChallengeDifficulty.INTERMEDIATE,
    durationDays: 30,
    reward: 'A 30-day progress reflection',
    imageUrl: 'https://images.unsplash.com/photo-1500530855697-b586d89ba3ee?auto=format&fit=crop&w=960&q=85'
  }
];

async function main(): Promise<void> {
  let owner = await prisma.user.findUnique({ where: { email: 'steadyai-challenges@steadyai.local' }, select: { id: true } });
  if (!owner) {
    owner = await prisma.user.create({
      data: {
        email: 'steadyai-challenges@steadyai.local',
        username: 'steadyai_challenges',
        displayName: 'SteadyAI Wellness',
        onboardingCompleted: true
      },
      select: { id: true }
    });
  }

  let group = await prisma.communityGroup.findFirst({
    where: { name: 'SteadyAI Wellness Challenges', ownerId: owner.id },
    select: { id: true }
  });
  if (!group) {
    group = await prisma.communityGroup.create({
      data: { name: 'SteadyAI Wellness Challenges', description: 'Supportive, low-pressure wellness challenges.', ownerId: owner.id },
      select: { id: true }
    });
  }

  const startsAt = new Date();
  startsAt.setUTCHours(0, 0, 0, 0);
  for (const sample of sampleChallenges) {
    if (await prisma.challenge.findUnique({ where: { id: sample.id }, select: { id: true } })) continue;
    const endsAt = new Date(startsAt);
    endsAt.setUTCDate(endsAt.getUTCDate() + sample.durationDays);
    await prisma.challenge.create({
      data: {
        ...sample,
        groupId: group.id,
        creatorId: owner.id,
        startsAt,
        endsAt,
        status: ChallengeStatus.ACTIVE
      }
    });
  }

  console.log('Challenge catalog seed completed without changing existing challenge records.');
}

void main()
  .catch((error) => {
    console.error(error);
    process.exitCode = 1;
  })
  .finally(async () => {
    await prisma.$disconnect();
  });