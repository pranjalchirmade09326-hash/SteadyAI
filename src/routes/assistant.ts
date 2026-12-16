import { randomUUID } from 'crypto';
import type { FastifyInstance } from 'fastify';
import { AgentEventType, MealType, NutritionInputType } from '@prisma/client';

import { steadyAiInternalRuntime } from '../agents/runtime/steadyai-internal.runtime';
import type { AgentCapabilityId } from '../agents/runtime/types';
import { getPrismaClient } from '../db/prisma';
import { authenticateRequest, optionalAuthenticateRequest } from '../middleware/auth';
import type { AgentChatType } from '../services/agent-chat.service';
import { generateAgentChatReply } from '../services/agent-chat.service';
import { generateEducatorLesson } from '../services/educator.service';
import { attachExerciseMedia } from '../services/exercise-media.service';
import { ingestNutrition } from '../services/nutrition.service';
import { generateMcpUserSummary } from '../services/mcp-user-summary.service';
import type { McpUserSummary } from '../mcp/userSummary';
import {
  getLatestWorkoutSessionInsight,
  getWorkoutHistorySummary,
  getWorkoutPreferences
} from '../services/workout-session.service';

interface AssistantMessageBody {
  message: string;
  conversationId?: string;
<<<<<<< HEAD
=======
}

interface AssistantHistoryQuery {
  conversationId?: string;
  limit?: string;
}

interface CanonicalHistoryMessage {
  id: string;
  role: 'user' | 'assistant';
  content: string;
  createdAt: string;
  cards?: AssistantCard[];
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
}

type AssistantRoute =
  | { type: 'AGENT'; agentType: AgentChatType; toolName: 'steadyai.ask_agent' }
  | { type: 'WORKOUT'; toolName: 'steadyai.workout_coach' }
  | { type: 'EDUCATOR'; toolName: 'steadyai.educator_help' };

type AssistantIntent =
  | 'FITNESS'
  | 'NUTRITION'
  | 'TRACKING'
  | 'CHECK_IN'
  | 'COMMUNITY'
  | 'REPORTS'
  | 'STORE'
  | 'EDUCATION'
  | 'GENERAL';

interface AssistantCard {
  id: string;
  type: 'summary' | 'reasoning' | 'next_steps';
  title: string;
  body?: string;
  items?: string[];
  actions?: Array<{ label: string; prompt: string }>;
}

interface AssistantWorkoutExercise {
  name: string;
  durationMin: number;
  reps: string;
  thumbnailLabel?: string;
  mediaUrl?: string;
  mediaType?: 'GIF' | 'MP4' | 'IMAGE' | 'NONE';
  gifUrl?: string;
  videoUrl?: string;
  demoUrl?: string;
  note: string;
}

interface AssistantWorkoutPlan {
  planId: string;
  title: string;
  focus: string;
  estimatedTotalMin: number;
  exercises: AssistantWorkoutExercise[];
}

interface AssistantMealOption {
  name: string;
  imageUrl: string;
  calories: number;
  proteinG: number;
  prepTimeMin: number;
  tags: string[];
  ingredients: string[];
  steps: string[];
  note: string;
  youtubeSearchQuery?: string;
  videoUrls?: string[];
}

interface AssistantMealPlan {
  planId: string;
  title: string;
  goal: string;
  options: AssistantMealOption[];
}

interface AssistantNutritionLog {
  entryId: string;
  mealText: string;
  consumedAt: string;
  totals: {
    calories: number;
    proteinG: number;
    carbsG: number;
    fatG: number;
  };
  todaySummary: {
    calories: number;
    proteinG: number;
    carbsG: number;
    fatG: number;
    entries: number;
  };
}

function pickAssistantRoute(message: string): AssistantRoute {
  const normalized = message.toLowerCase();

  if (/\b(myth|misinformation|evidence|study|citation|true or false)\b/.test(normalized)) {
    return { type: 'EDUCATOR', toolName: 'steadyai.educator_help' };
  }

  if (/\b(workout|fitness|exercise|training|strength|cardio|video|videos|routine|stretch|yoga|squat|pushup|push-up|pullup|abs|core|hiit|legs?|arms?|chest)\b/.test(normalized)) {
    return { type: 'WORKOUT', toolName: 'steadyai.workout_coach' };
  }

  if (/\b(meal|nutrition|grocery|protein|calorie|diet|lunch|dinner|breakfast|snack|chicken)\b/.test(normalized)) {
    return { type: 'AGENT', agentType: 'MEAL_PLANNER', toolName: 'steadyai.ask_agent' };
  }

  if (/\b(community|post|reply|engage|peer)\b/.test(normalized)) {
    return { type: 'AGENT', agentType: 'COMMUNITY_GUIDE', toolName: 'steadyai.ask_agent' };
  }

  return { type: 'AGENT', agentType: 'HABIT_COACH', toolName: 'steadyai.ask_agent' };
}

function isNutritionLogRequest(message: string): boolean {
  return /\b(log|logged|track|record|save|ate|had)\b.*\b(meal|lunch|dinner|breakfast|snack|food|intake)\b/i.test(message)
    || /\b(log|track|record|save)\b/i.test(message);
}

function extractMealText(message: string): string {
  return message
    .replace(/^\s*(please\s+)?(log|track|record|save)\s+(to\s+)?(my\s+)?(meal|lunch|dinner|breakfast|snack|food|intake)?\s*:?\s*/i, '')
    .trim();
}

function detectAssistantIntent(message: string): AssistantIntent {
  const normalized = message.toLowerCase();

  if (/\b(myth|misinformation|evidence|study|citation|true or false)\b/.test(normalized)) {
    return 'EDUCATION';
  }
  if (/\b(workout|fitness|exercise|training|routine|strength|cardio|video|videos|routine|stretch|yoga|squat|pushup|push-up|pullup|abs|core|hiit|legs?|arms?|chest)\b/.test(normalized)) {
    return 'FITNESS';
  }
  if (/\b(meal|nutrition|grocery|protein|calorie|diet|macro|lunch|dinner|breakfast|snack|chicken)\b/.test(normalized)) {
    return 'NUTRITION';
  }
  if (/\b(track|tracking|sync|steps|sleep|heart rate|phone data|health connect|wearable|device data)\b/.test(normalized)) {
    return 'TRACKING';
  }
  if (/\b(check-?in|streak|habit|consistency|missed)\b/.test(normalized)) {
    return 'CHECK_IN';
  }
  if (/\b(community|post|reply|engage|peer)\b/.test(normalized)) {
    return 'COMMUNITY';
  }
  if (/\b(report|trend|summary|analytics|insight)\b/.test(normalized)) {
    return 'REPORTS';
  }
  if (/\b(store|product|buy|purchase|coach feedback)\b/.test(normalized)) {
    return 'STORE';
  }

  return 'GENERAL';
}

function buildCards(input: {
  reply: string;
  reasoning: Array<{ title: string; detail: string }>;
  route: AssistantRoute;
  intent: AssistantIntent;
}): AssistantCard[] {
  const cards: AssistantCard[] = [
    {
      id: 'summary',
      type: 'summary',
      title: 'Assistant Summary',
      body: input.reply
    }
  ];

  if (input.reasoning.length > 0) {
    cards.push({
      id: 'reasoning',
      type: 'reasoning',
      title: 'Why This Response',
      items: input.reasoning.slice(0, 4).map((step) => `${step.title}: ${step.detail}`)
    });
  }

  const nextSteps =
    input.intent === 'TRACKING'
      ? ['Review data permissions.', 'Sync today\'s steps and activity.', 'Use reports to spot patterns before changing the plan.']
      : input.route.type === 'WORKOUT'
      ? ['Try the workout today.', 'Ask for an easier version if needed.', 'Log how it felt when finished.']
      : input.route.type === 'EDUCATOR'
      ? ['Ask for one practical example.', 'Ask for one citation-backed clarification.', 'Ask for a myth-safe rephrase.']
      : input.route.agentType === 'MEAL_PLANNER'
        ? ['Ask for a 3-day plan.', 'Ask for a grocery list.', 'Ask for low-prep alternatives.']
        : input.route.agentType === 'COMMUNITY_GUIDE'
          ? ['Ask for one post draft.', 'Ask for one supportive reply.', 'Ask for one peer outreach message.']
          : ['Ask for a 7-day reset plan.', 'Ask for one tiny daily habit.', 'Ask for a fallback plan on busy days.'];

  cards.push({
    id: 'next',
    type: 'next_steps',
    title: 'Suggested Next Steps',
    items: nextSteps,
    actions:
      input.intent === 'TRACKING'
        ? [
            { label: 'Review Permissions', prompt: 'Show me which phone and health data permissions I should enable first.' },
            { label: 'Sync Activity', prompt: 'Help me sync today’s phone activity data into Steady AI.' },
            { label: 'Explain Reports', prompt: 'Explain how to use synced phone data in my weekly report.' }
          ]
        : input.route.type === 'WORKOUT'
        ? [
            { label: 'Make It Easier', prompt: 'Make this workout easier and more joint-friendly.' },
            { label: 'No Equipment Version', prompt: 'Modify this workout so it uses no equipment.' },
            { label: 'Log After Workout', prompt: 'Help me log this workout after I finish.' }
          ]
        : input.route.type === 'EDUCATOR'
        ? [
            { label: 'Practical Example', prompt: 'Give me one practical example I can apply this week.' },
            { label: 'Cited Clarification', prompt: 'Clarify this with one citation-backed explanation.' },
            { label: 'Non-Confrontational Rephrase', prompt: 'Rephrase this correction in a non-confrontational tone.' }
          ]
        : input.route.agentType === 'MEAL_PLANNER'
          ? [
              { label: '3-Day Plan', prompt: 'Create a simple 3-day plan for this goal.' },
              { label: 'Grocery List', prompt: 'Generate a grocery list for that 3-day plan.' },
              { label: 'Low-Prep Version', prompt: 'Give a lower-prep version with faster meals.' }
            ]
          : input.route.agentType === 'COMMUNITY_GUIDE'
            ? [
                { label: 'Draft Post', prompt: 'Draft one supportive community post I can publish today.' },
                { label: 'Reply Draft', prompt: 'Draft one supportive reply to a peer who missed check-ins.' },
                { label: 'Peer Outreach', prompt: 'Give one short peer outreach message I can send.' }
              ]
            : [
                { label: '7-Day Reset', prompt: 'Give me a 7-day reset plan with small daily actions.' },
                { label: 'Tiny Habit', prompt: 'Suggest one tiny habit I can complete in under 10 minutes daily.' },
                { label: 'Busy Day Fallback', prompt: 'Give a fallback plan for overtime or very busy days.' }
              ]
  });

  return cards;
}

function randomPlanId(): string {
  return `plan-${Math.random().toString(36).slice(2, 10)}`;
}

function parseRequestedDuration(prompt: string): number | null {
  const match = prompt.match(/\b(\d{1,3})\s*(?:min|mins|minute|minutes)\b/i);
  if (!match) {
    return null;
  }

  const value = Number(match[1]);
  if (!Number.isFinite(value) || value < 5 || value > 120) {
    return null;
  }

  return Math.round(value);
}

function scaleWorkoutDuration(plan: AssistantWorkoutPlan, targetMinutes: number | null): AssistantWorkoutPlan {
  if (!targetMinutes || plan.estimatedTotalMin <= 0) {
    return plan;
  }

  const ratio = Math.max(0.6, Math.min(1.8, targetMinutes / plan.estimatedTotalMin));
  const exercises = plan.exercises.map((exercise) => ({
    ...exercise,
    durationMin: Math.max(2, Math.round(exercise.durationMin * ratio))
  }));

  return {
    ...plan,
    estimatedTotalMin: exercises.reduce((sum, exercise) => sum + exercise.durationMin, 0),
    exercises
  };
}

function buildWorkoutPlan(prompt: string): AssistantWorkoutPlan {
  const normalized = prompt.toLowerCase();
  const lowImpact = /\b(low[-\s]?impact|no[-\s]?impact|joint[-\s]?friendly|knee)\b/.test(normalized);
  const noEquipment = /\b(no equipment|bodyweight|without equipment)\b/.test(normalized);
  const harder = /\b(harder|advanced|intense|challenge)\b/.test(normalized);
  const easier = /\b(easy|easier|beginner|recover|gentle)\b/.test(normalized) || lowImpact;

  // Detect specific workout type or muscle group from prompt
  const isYoga = /\b(yoga|stretch(ing)?|flexibility|mobility|poses?)\b/.test(normalized);
  const isHiit = /\b(hiit|high[-\s]?intensity|interval|circuit|tabata)\b/.test(normalized);
  const isCardio = /\b(cardio|running|jogging|treadmill|cycling|bike|swimming|aerobic)\b/.test(normalized);
  const isUpperBody = /\b(upper[-\s]?body|chest|back|shoulder|arm|bicep|tricep|pull[-\s]?up|bench|row|press)\b/.test(normalized);
  const isLowerBody = /\b(lower[-\s]?body|leg|quad|hamstring|glute|calf|squat|lunge|deadlift)\b/.test(normalized);
  const isCore = /\b(core|ab(s|dominal)?|plank|crunch|sit[-\s]?up|oblique|six[-\s]?pack)\b/.test(normalized);
  const isBack = /\b(back|spine|lat|rhomboid|row|deadlift|pull[-\s]?up|rear)\b/.test(normalized);

  let base: AssistantWorkoutExercise[];
  let focus: string;
  let title: string;

  if (isYoga) {
    focus = easier ? 'Gentle yoga and mobility' : harder ? 'Power yoga and deep stretching' : 'Yoga and flexibility';
    title = 'Yoga & Flexibility Session';
    base = [
      {
        name: 'Cat-Cow Stretch',
        durationMin: 3,
        reps: '10 slow cycles, syncing movement with breath',
        note: 'Inhale as you arch the back (cow), exhale as you round it (cat).'
      },
      {
        name: 'Downward Dog',
        durationMin: 3,
        reps: harder ? '4 holds of 45 seconds' : '3 holds of 30 seconds',
        note: 'Press heels toward the floor and keep a long spine.'
      },
      {
        name: harder ? 'Warrior II → Reverse Warrior' : 'Warrior I',
        durationMin: 4,
        reps: '3 rounds of 30 seconds per side',
        note: 'Keep the front knee over the ankle and breathe steadily.'
      },
      {
        name: 'Seated Forward Fold',
        durationMin: 3,
        reps: '3 holds of 30 seconds',
        note: 'Hinge from the hips, not the lower back, and relax the neck.'
      },
      {
        name: harder ? 'Pigeon Pose' : 'Supine Twist',
        durationMin: 4,
        reps: '30–45 seconds each side',
        note: harder ? 'Support the hip with a folded blanket if needed.' : 'Let gravity do the work; avoid forcing the rotation.'
      },
      {
        name: 'Savasana (Rest)',
        durationMin: easier ? 5 : 3,
        reps: 'Lie still and breathe deeply',
        note: 'Relax every muscle group and allow the body to integrate the session.'
      }
    ];
  } else if (isHiit) {
    focus = easier ? 'Low-intensity interval training' : harder ? 'Advanced HIIT conditioning' : 'High-intensity interval training';
    title = 'HIIT Circuit Workout';
    base = [
      {
        name: 'Jumping Jacks',
        durationMin: 2,
        reps: '30 seconds on, 10 seconds rest × 3',
        note: 'Warm up the whole body at a moderate pace.'
      },
      {
        name: harder ? 'Burpees' : 'Squat Jumps',
        durationMin: 4,
        reps: harder ? '40 seconds on, 20 seconds rest × 4' : '30 seconds on, 15 seconds rest × 3',
        note: harder ? 'Land softly and go right into the next rep.' : 'Land with soft knees and reset before the next jump.'
      },
      {
        name: 'Push-Up',
        durationMin: 3,
        reps: harder ? '40 seconds on, 20 seconds rest × 3' : '30 seconds on, 15 seconds rest × 3',
        note: 'Maintain a rigid plank position throughout each rep.'
      },
      {
        name: harder ? 'Mountain Climbers' : 'High Knees',
        durationMin: 3,
        reps: '40 seconds on, 20 seconds rest × 3',
        note: harder ? 'Drive knees toward the chest as fast as form allows.' : 'Pump arms and drive knees to hip height.'
      },
      {
        name: 'Alternating Reverse Lunges',
        durationMin: 3,
        reps: harder ? '40 seconds on, 20 seconds rest × 3' : '30 seconds on, 15 seconds rest × 3',
        note: 'Stay tall and controlled even when fatigued.'
      },
      {
        name: 'Forearm Plank Hold',
        durationMin: 3,
        reps: harder ? '3 × 45 seconds' : '3 × 30 seconds',
        note: 'Use the rest period to fully recover breathing before the next set.'
      }
    ];
  } else if (isCardio) {
    focus = easier ? 'Light aerobic conditioning' : harder ? 'Cardio endurance challenge' : 'Steady-state cardio session';
    title = 'Cardio Conditioning Workout';
    base = [
      {
        name: 'Brisk Walk or Light Jog',
        durationMin: 5,
        reps: 'Warm-up pace for 5 minutes',
        note: 'Start easy and let heart rate rise gradually.'
      },
      {
        name: harder ? 'Run or Fast Jog Intervals' : 'Steady Jog or Brisk Walk',
        durationMin: harder ? 6 : 8,
        reps: harder ? '1 min fast, 1 min easy × 3 rounds' : 'Continuous at conversational pace',
        note: harder ? 'You should be breathing hard but able to say short phrases.' : 'Aim for a pace where you can still hold a conversation.'
      },
      {
        name: 'High Knees',
        durationMin: 3,
        reps: '3 rounds of 30 seconds with 15 second rest',
        note: 'Drive knees up to hip height and pump arms for rhythm.'
      },
      {
        name: harder ? 'Jump Rope or Jumping Jacks' : 'Side Steps or Step Touch',
        durationMin: 4,
        reps: '3 rounds of 40 seconds',
        note: 'Keep energy up and maintain a steady rhythm.'
      },
      {
        name: 'Cool-Down Walk',
        durationMin: 4,
        reps: 'Walk at easy pace',
        note: 'Gradually lower heart rate before stopping.'
      },
      {
        name: 'Standing Hamstring & Quad Stretch',
        durationMin: 3,
        reps: '30 seconds each muscle, each side',
        note: 'Never skip the cool-down stretch after cardio.'
      }
    ];
  } else if (isBack) {
    focus = easier ? 'Beginner back strengthening' : harder ? 'Back strength and pulling power' : 'Back strength and posture';
    title = 'Back Strengthening Workout';
    base = [
      {
        name: 'Cat-Cow Warm-Up',
        durationMin: 2,
        reps: '10 slow cycles',
        note: 'Mobilize the whole spine before loading it.'
      },
      {
        name: noEquipment ? 'Superman Hold' : 'Dumbbell Row',
        durationMin: 4,
        reps: harder ? '4 sets of 12 reps per side' : easier ? '3 sets of 8 reps' : '3 sets of 10 reps',
        note: noEquipment ? 'Squeeze the glutes and hold the top position for 2 seconds.' : 'Keep the back flat and elbow close to the body.'
      },
      {
        name: 'Reverse Snow Angel (Prone)',
        durationMin: 3,
        reps: '3 sets of 12 slow reps',
        note: 'Keep arms off the floor throughout; squeeze shoulder blades together.'
      },
      {
        name: noEquipment ? 'Bodyweight Deadlift Hinge' : 'Romanian Deadlift',
        durationMin: 4,
        reps: harder ? '4 sets of 12 reps' : easier ? '3 sets of 8 reps' : '3 sets of 10 reps',
        note: 'Hinge from hips with a flat back; feel the hamstrings stretch.'
      },
      {
        name: harder ? 'Pull-Up or Negative Pull-Up' : 'Inverted Row or Band Pull-Apart',
        durationMin: 4,
        reps: harder ? '3 sets of 6–8 reps' : '3 sets of 12 reps',
        note: harder ? 'Focus on full range of motion and avoid swinging.' : 'Squeeze the shoulder blades at the peak of the movement.'
      },
      {
        name: 'Child\'s Pose',
        durationMin: 2,
        reps: 'Hold 30–45 seconds × 2',
        note: 'Decompress the spine and relax after the pulling work.'
      }
    ];
  } else if (isUpperBody) {
    focus = easier ? 'Beginner upper body toning' : harder ? 'Upper body strength and muscle' : 'Upper body strength';
    title = 'Upper Body Workout';
    base = [
      {
        name: 'Arm Circles & Shoulder Rolls',
        durationMin: 2,
        reps: '20 circles each direction',
        note: 'Warm up the shoulder joints before loading them.'
      },
      {
        name: harder ? 'Wide-Grip Push-Up' : 'Standard Push-Up',
        durationMin: 4,
        reps: harder ? '4 sets of 12 reps' : easier ? '3 sets of 6–8 reps' : '3 sets of 10 reps',
        note: 'Use wall or incline if floor push-ups are too difficult.'
      },
      {
        name: noEquipment ? 'Pike Push-Up (Shoulder Press)' : 'Overhead Press',
        durationMin: 4,
        reps: harder ? '4 sets of 10 reps' : easier ? '3 sets of 8 reps' : '3 sets of 10 reps',
        note: 'Press directly overhead and avoid flaring the elbows excessively.'
      },
      {
        name: noEquipment ? 'Diamond Push-Up' : 'Tricep Dip',
        durationMin: 3,
        reps: harder ? '3 sets of 12 reps' : easier ? '3 sets of 6 reps' : '3 sets of 8 reps',
        note: 'Keep elbows close to the body and lower with control.'
      },
      {
        name: noEquipment ? 'Doorframe Curl or Towel Curl' : 'Bicep Curl',
        durationMin: 3,
        reps: harder ? '3 sets of 12 reps per side' : easier ? '3 sets of 8 reps' : '3 sets of 10 reps',
        note: 'Squeeze at the top and lower slowly to maximize muscle work.'
      },
      {
        name: 'Band Pull-Apart or Rear Delt Fly',
        durationMin: 3,
        reps: '3 sets of 15 reps',
        note: 'Pull the band or arms apart slowly to strengthen rear deltoids and improve posture.'
      }
    ];
  } else if (isLowerBody) {
    focus = easier ? 'Beginner leg toning' : harder ? 'Lower body strength and power' : 'Lower body strength';
    title = 'Lower Body Workout';
    base = [
      {
        name: 'Leg Swing & Hip Circle Warm-Up',
        durationMin: 2,
        reps: '10 swings each direction, each leg',
        note: 'Loosen the hips and knees before loading the lower body.'
      },
      {
        name: harder ? 'Jump Squat' : lowImpact ? 'Bodyweight Box Squat' : 'Bodyweight Squat',
        durationMin: 4,
        reps: harder ? '4 sets of 15 reps' : easier ? '3 sets of 10 reps' : '3 sets of 12 reps',
        note: harder ? 'Land softly and immediately sink into the next rep.' : 'Keep chest tall and push through mid-foot.'
      },
      {
        name: lowImpact ? 'Step-Back Lunge' : 'Alternating Reverse Lunge',
        durationMin: 4,
        reps: harder ? '3 sets of 14 reps per side' : easier ? '3 sets of 8 reps per side' : '3 sets of 10 reps per side',
        note: 'Keep the front shin vertical and avoid the knee caving inward.'
      },
      {
        name: 'Glute Bridge',
        durationMin: 3,
        reps: harder ? '4 sets of 20 reps' : easier ? '3 sets of 12 reps' : '3 sets of 15 reps',
        note: 'Squeeze the glutes hard at the top and hold for 1 second.'
      },
      {
        name: harder ? 'Single-Leg Romanian Deadlift' : 'Standing Hamstring Curl',
        durationMin: 4,
        reps: harder ? '3 sets of 10 reps per side' : '3 sets of 12 reps per side',
        note: harder ? 'Keep the hips square and the back flat throughout.' : 'Use a wall for balance if needed.'
      },
      {
        name: 'Calf Raise',
        durationMin: 2,
        reps: '3 sets of 20 reps',
        note: 'Rise onto the balls of the feet fully and lower with control.'
      }
    ];
  } else if (isCore) {
    focus = easier ? 'Beginner core stability' : harder ? 'Advanced core strength' : 'Core strength and stability';
    title = 'Core Workout';
    base = [
      {
        name: 'Dead Bug',
        durationMin: 3,
        reps: easier ? '3 sets of 6 reps per side' : '3 sets of 8 reps per side',
        note: 'Press the lower back into the floor the entire time and move slowly.'
      },
      {
        name: harder ? 'Hollow Body Hold' : 'Forearm Plank',
        durationMin: 4,
        reps: harder ? '4 sets of 30 seconds' : easier ? '3 sets of 20 seconds' : '3 sets of 30 seconds',
        note: harder ? 'Keep lower back pressed to the floor and arms extended.' : 'Squeeze glutes and brace the core as if absorbing a punch.'
      },
      {
        name: harder ? 'Bicycle Crunch' : 'Crunch',
        durationMin: 3,
        reps: harder ? '3 sets of 20 reps' : easier ? '3 sets of 10 reps' : '3 sets of 15 reps',
        note: 'Exhale at the top of every crunch and avoid pulling the neck.'
      },
      {
        name: 'Side Plank',
        durationMin: 3,
        reps: harder ? '3 sets of 40 seconds each side' : easier ? '3 sets of 20 seconds each side' : '3 sets of 30 seconds each side',
        note: 'Stack the feet or drop the bottom knee for an easier version.'
      },
      {
        name: harder ? 'V-Up' : 'Leg Raise',
        durationMin: 3,
        reps: harder ? '3 sets of 12 reps' : easier ? '3 sets of 8 reps' : '3 sets of 10 reps',
        note: harder ? 'Keep the lower back pressed to the floor on the way down.' : 'Lower the legs slowly and stop before the back arches.'
      },
      {
        name: 'Russian Twist',
        durationMin: 3,
        reps: harder ? '3 sets of 20 reps' : easier ? '3 sets of 10 reps' : '3 sets of 15 reps',
        note: 'Rotate from the waist, not just the arms, and keep feet off the ground for extra challenge.'
      }
    ];
  } else {
    // Default full-body plan
    focus = lowImpact ? 'Low-impact full-body consistency' : harder ? 'Strength and conditioning' : 'Full-body consistency';
    title = "Today's Workout Plan";
    base = [
      {
        name: lowImpact ? 'March in Place' : 'Jumping Jacks',
        durationMin: easier ? 3 : 4,
        reps: easier ? 'Move at a steady pace' : 'Complete 60 total reps',
        note: 'Warm up at a controlled pace and keep breathing steady.'
      },
      {
        name: lowImpact ? 'Bodyweight Box Squat' : 'Bodyweight Squat',
        durationMin: 4,
        reps: harder ? '4 sets of 15 reps' : easier ? '3 sets of 10 reps' : '3 sets of 12 reps',
        note: 'Keep chest upright and push through the heels.'
      },
      {
        name: harder ? 'Push-Up + Shoulder Tap' : 'Push-Up',
        durationMin: 4,
        reps: harder ? '4 sets of 10 reps' : easier ? '3 sets of 6 reps' : '3 sets of 8 reps',
        note: 'Use wall or incline push-ups if floor push-ups are too much.'
      },
      {
        name: lowImpact ? 'Glute Bridge' : 'Reverse Lunge',
        durationMin: 4,
        reps: harder ? '3 sets of 14 reps per side' : easier ? '3 sets of 8 reps per side' : '3 sets of 10 reps per side',
        note: lowImpact ? 'Drive through heels and squeeze glutes at the top.' : 'Keep the front knee stable over mid-foot.'
      },
      {
        name: 'Forearm Plank',
        durationMin: easier ? 3 : 4,
        reps: harder ? '4 sets of 45 seconds' : easier ? '3 sets of 20 seconds' : '3 sets of 30 seconds',
        note: 'Brace the core and keep hips level.'
      }
    ];

    if (harder && !lowImpact) {
      base.push({
        name: 'Mountain Climbers',
        durationMin: 3,
        reps: '3 rounds of 30 seconds',
        note: 'Optional finisher for extra conditioning.'
      });
    }
  }

  const exercises = noEquipment
    ? base.map((exercise) => ({
        ...exercise,
        note: `${exercise.note} No equipment required.`
      }))
    : base;

  const plan: AssistantWorkoutPlan = {
    planId: randomPlanId(),
    title,
    focus,
    estimatedTotalMin: exercises.reduce((sum, exercise) => sum + exercise.durationMin, 0),
    exercises
  };

  return scaleWorkoutDuration(plan, parseRequestedDuration(prompt));
}

function formatWorkoutReply(plan: AssistantWorkoutPlan): string {
  const exercises = plan.exercises
    .map((exercise, index) => `${index + 1}. ${exercise.name} - ${exercise.durationMin} minutes. Do ${exercise.reps}. ${exercise.note}`)
    .join('\n');

  return `${plan.title}: ${plan.focus}. Estimated time: ${plan.estimatedTotalMin} minutes.\n\n${exercises}\n\nMove at a conversational pace, stop if pain appears, and choose the easier variation when form breaks.`;
}

function buildFallbackMealPlan(prompt: string): AssistantMealPlan {
  const normalized = prompt.toLowerCase();
  const wantsLowCalorie = /\b(low[-\s]?calorie|light|lean|calorie deficit|weight loss)\b/.test(normalized);
  const wantsChicken = /\bchicken\b/.test(normalized);
  const mealName = /\blunch\b/.test(normalized) ? 'lunch' : /\bdinner\b/.test(normalized) ? 'dinner' : 'meal';
  const protein = wantsChicken ? 'chicken' : 'lean protein';

  const options: AssistantMealOption[] = [
    {
      name: wantsChicken ? 'Lemon Herb Chicken Salad Bowl' : 'Lean Protein Salad Bowl',
      imageUrl: 'https://images.unsplash.com/photo-1546069901-ba9599a7e63c?auto=format&fit=crop&w=900&q=80',
      calories: wantsLowCalorie ? 390 : 480,
      proteinG: wantsChicken ? 42 : 34,
      prepTimeMin: 18,
      tags: ['high protein', 'low calorie', 'fresh'],
      ingredients: [
        `4 oz grilled ${protein}`,
        '3 cups romaine or mixed greens',
        '1 cup cucumber, tomato, and bell pepper',
        '1/4 avocado or 1 tbsp olive-oil vinaigrette',
        'lemon juice, herbs, pepper, and a pinch of salt'
      ],
      steps: [
        `Season and grill or pan-sear the ${protein}.`,
        'Build the greens and vegetables in a bowl.',
        'Slice protein on top and finish with lemon vinaigrette.'
      ],
      note: 'Use extra vegetables for volume without adding many calories.',
      youtubeSearchQuery: 'lemon herb chicken salad bowl healthy recipe',
      videoUrls: []
    },
    {
      name: wantsChicken ? 'Chicken Lettuce Wrap Plate' : 'Protein Lettuce Wrap Plate',
      imageUrl: 'https://images.unsplash.com/photo-1512621776951-a57141f2eefd?auto=format&fit=crop&w=900&q=80',
      calories: wantsLowCalorie ? 360 : 450,
      proteinG: wantsChicken ? 38 : 30,
      prepTimeMin: 15,
      tags: ['quick', 'low carb', 'crunchy'],
      ingredients: [
        `4 oz shredded ${protein}`,
        'large romaine or butter lettuce leaves',
        'shredded carrots and cabbage',
        '2 tbsp Greek-yogurt herb sauce',
        'optional: 1 small whole-grain pita if you need more carbs'
      ],
      steps: [
        `Warm the ${protein} with garlic, pepper, and paprika.`,
        'Fill lettuce leaves with vegetables and protein.',
        'Drizzle yogurt sauce and serve with optional pita.'
      ],
      note: 'Good when you want a lighter lunch that still feels filling.',
      youtubeSearchQuery: 'healthy chicken lettuce wraps recipe',
      videoUrls: []
    },
    {
      name: wantsChicken ? 'Chicken Vegetable Soup + Side Salad' : 'Vegetable Protein Soup + Side Salad',
      imageUrl: 'https://images.unsplash.com/photo-1547592180-85f173990554?auto=format&fit=crop&w=900&q=80',
      calories: wantsLowCalorie ? 330 : 420,
      proteinG: wantsChicken ? 35 : 28,
      prepTimeMin: 25,
      tags: ['warm', 'meal prep', 'filling'],
      ingredients: [
        `4 oz diced ${protein}`,
        '2 cups low-sodium broth',
        'zucchini, spinach, celery, carrots, and onion',
        '1/2 cup beans or cauliflower rice',
        'side salad with vinegar-based dressing'
      ],
      steps: [
        'Simmer broth, vegetables, and seasoning until tender.',
        `Add cooked ${protein} and warm through.`,
        'Serve with a simple side salad.'
      ],
      note: 'Soup is useful for appetite control because it adds volume and hydration.',
      youtubeSearchQuery: 'healthy chicken vegetable soup recipe',
      videoUrls: []
    }
  ];

  return {
    planId: `meal-${Math.random().toString(36).slice(2, 10)}`,
    title: `${wantsLowCalorie ? 'Low-calorie' : 'Balanced'} ${wantsChicken ? 'chicken ' : ''}${mealName} ideas`,
    goal: `Create a practical ${mealName} with ${protein}, enough protein to feel satisfied, and simple ingredients.`,
    options
  };
}

function mealTypeFromPrompt(prompt: string): MealType | null {
  const normalized = prompt.toLowerCase();
  if (/\bbreakfast\b/.test(normalized)) return MealType.BREAKFAST;
  if (/\blunch\b/.test(normalized)) return MealType.LUNCH;
  if (/\bdinner\b/.test(normalized)) return MealType.DINNER;
  if (/\bsnack\b/.test(normalized)) return MealType.SNACK;
  return null;
}

function mealLabel(mealType: MealType | null): string {
  if (!mealType) return 'meal';
  return mealType.toLowerCase();
}

function jsonStringArray(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

async function buildMealPlan(prompt: string, userId?: string): Promise<AssistantMealPlan> {
  const fallback = buildFallbackMealPlan(prompt);
  const normalized = prompt.toLowerCase();
  const mealType = mealTypeFromPrompt(prompt);
  const prisma = getPrismaClient();

  try {
    const user = userId
      ? await prisma.user.findUnique({
          where: { id: userId },
          select: { dietaryPreferences: true, personalizedRecommendations: true }
        })
      : null;
    const dietaryPreferences = user?.personalizedRecommendations ? user.dietaryPreferences.map((item) => item.toLowerCase()) : [];
    const templates = await prisma.mealTemplate.findMany({
      where: {
        isActive: true,
        ...(mealType ? { mealType } : {})
      },
      orderBy: [{ calories: 'asc' }, { proteinG: 'desc' }]
    });

    const ranked = templates
      .map((template) => {
        const haystack = [
          template.name,
          template.description ?? '',
          template.mealType,
          ...template.goalTags,
          ...template.dietTags,
          ...template.cuisineTags,
          ...jsonStringArray(template.ingredients)
        ].join(' ').toLowerCase();

        let score = 0;
        if (mealType && template.mealType === mealType) score += 4;
        if (/\b(low[-\s]?calorie|light|lean|weight loss|calorie deficit)\b/.test(normalized) && template.goalTags.includes('low-calorie')) score += 4;
        if (/\b(high[-\s]?protein|protein)\b/.test(normalized) && template.goalTags.includes('high-protein')) score += 3;
        if (/\b(chicken)\b/.test(normalized) && haystack.includes('chicken')) score += 5;
        if (/\b(vegetarian|veggie)\b/.test(normalized) && template.dietTags.includes('vegetarian')) score += 5;
        if (/\b(vegan)\b/.test(normalized) && template.dietTags.includes('vegan')) score += 5;
        if (/\b(gluten[-\s]?free)\b/.test(normalized) && template.dietTags.includes('gluten-free')) score += 4;
        if (/\b(quick|fast|easy)\b/.test(normalized) && template.prepTimeMin <= 15) score += 3;
        for (const preference of dietaryPreferences) {
          if (template.dietTags.some((tag) => tag.toLowerCase() === preference)) score += 5;
        }

        return { template, score };
      })
      .sort((a, b) => b.score - a.score || b.template.calories - a.template.calories);

    const selected = ranked.slice(0, 3).map(({ template }) => ({
      name: template.name,
      imageUrl: template.imageUrl ?? fallback.options[0]?.imageUrl ?? '',
      calories: template.calories,
      proteinG: Number(template.proteinG ?? 0),
      prepTimeMin: template.prepTimeMin,
      tags: [...template.goalTags, ...template.dietTags].slice(0, 4),
      ingredients: jsonStringArray(template.ingredients),
      steps: jsonStringArray(template.steps),
      note: template.description ?? 'Nutrition values are estimates and may vary by ingredient brand and portion size.',
      youtubeSearchQuery: template.youtubeSearchQuery ?? `${template.name} healthy recipe`,
      videoUrls: template.videoUrls
    }));

    if (selected.length === 0) {
      return fallback;
    }

    return {
      planId: `meal-${Math.random().toString(36).slice(2, 10)}`,
      title: `${mealType ? `${mealLabel(mealType)} ` : ''}ideas from your meal catalog`.replace(/^./, (char) => char.toUpperCase()),
      goal: `Picked from ${selected.length} curated meal template${selected.length === 1 ? '' : 's'} based on your request.`,
      options: selected
    };
  } catch {
    return fallback;
  }
}

function formatMealReply(plan: AssistantMealPlan): string {
  const options = plan.options
    .map((option, index) => `${index + 1}. ${option.name} - about ${option.calories} calories, ${option.proteinG}g protein, ${option.prepTimeMin} min prep.`)
    .join('\n');

  return `${plan.title}. ${plan.goal}\n\n${options}\n\nPick the option that fits your appetite today. Adjust portions based on hunger, activity level, and any medical guidance you follow.`;
}

function knownMealItems(mealText: string) {
  const normalized = mealText.toLowerCase();
  if (!normalized.includes('lemon herb chicken salad')) {
    return undefined;
  }

  return [
    {
      name: 'Lemon herb grilled chicken',
      quantity: 4,
      unit: 'oz',
      calories: 190,
      proteinG: 35,
      carbsG: 0,
      fatG: 5,
      confidence: 0.85
    },
    {
      name: 'Mixed greens and vegetables',
      quantity: 3,
      unit: 'cups',
      calories: 80,
      proteinG: 4,
      carbsG: 14,
      fatG: 1,
      confidence: 0.8
    },
    {
      name: 'Light lemon herb dressing',
      quantity: 1,
      unit: 'tbsp',
      calories: 70,
      proteinG: 0,
      carbsG: 2,
      fatG: 7,
      confidence: 0.75
    }
  ];
}

async function getNutritionSummaryToday(userId: string): Promise<AssistantNutritionLog['todaySummary']> {
  const prisma = getPrismaClient();
  const start = new Date();
  start.setUTCHours(0, 0, 0, 0);
  const rows = await prisma.nutritionEntry.findMany({
    where: {
      userId,
      consumedAt: { gte: start }
    },
    select: {
      totalCalories: true,
      totalProteinG: true,
      totalCarbsG: true,
      totalFatG: true
    }
  });

  const totals = rows.reduce(
    (acc, row) => {
      acc.calories += row.totalCalories ?? 0;
      acc.proteinG += Number(row.totalProteinG ?? 0);
      acc.carbsG += Number(row.totalCarbsG ?? 0);
      acc.fatG += Number(row.totalFatG ?? 0);
      return acc;
    },
    { calories: 0, proteinG: 0, carbsG: 0, fatG: 0 }
  );

  return {
    ...totals,
    entries: rows.length
  };
}

<<<<<<< HEAD
async function buildAssistantContext(userId: string): Promise<McpUserSummary | undefined> {
  const prisma = getPrismaClient();
  const user = await prisma.user.findUnique({
    where: { id: userId },
    select: {
      id: true,
      onboardingCompleted: true,
      primaryGoal: true,
      experienceLevel: true,
      dietaryPreferences: true,
      timeAvailability: true,
      personalizedRecommendations: true
    }
  });
  if (!user) return undefined;
  const usePersonalization = user.personalizedRecommendations;
  if (!usePersonalization) {
    return generateMcpUserSummary({
      profile: {
        userId: user.id,
        onboardingCompleted: user.onboardingCompleted,
        primaryGoal: null,
        experienceLevel: null,
        dietaryPreferences: [],
        timeAvailability: null
      }
    });
  }

  const [participation, community, purchaseStats, latestPurchase, recentPurchases] = await Promise.all([
    prisma.challengeParticipation.findFirst({
      where: { userId, status: 'JOINED', challenge: { status: 'ACTIVE' } },
      include: { checkIns: { orderBy: { checkInDate: 'desc' }, select: { checkInDate: true, participationStatus: true } } },
      orderBy: { createdAt: 'desc' }
    }),
    Promise.all([
      prisma.post.count({ where: { authorId: userId } }),
      prisma.reaction.count({ where: { userId } }),
      prisma.reaction.count({ where: { post: { authorId: userId } } }),
      prisma.post.findFirst({ where: { authorId: userId }, orderBy: { createdAt: 'desc' }, select: { createdAt: true } })
    ]),
    prisma.purchase.aggregate({ where: { buyerId: userId }, _count: { _all: true }, _sum: { totalCents: true } }),
    prisma.purchase.findFirst({ where: { buyerId: userId }, orderBy: { createdAt: 'desc' }, select: { createdAt: true } }),
    prisma.purchase.findMany({ where: { buyerId: userId }, orderBy: { createdAt: 'desc' }, take: 10, select: { productId: true } })
  ]);
  const checkIns = participation?.checkIns ?? [];
  const completed = checkIns.filter((item) => item.participationStatus === 'COMPLETED').length;
  const partial = checkIns.filter((item) => item.participationStatus === 'PARTIAL').length;
  const skipped = checkIns.filter((item) => item.participationStatus === 'SKIPPED').length;

  return generateMcpUserSummary({
    profile: {
      userId: user.id,
      onboardingCompleted: user.onboardingCompleted,
      primaryGoal: usePersonalization ? user.primaryGoal : null,
      experienceLevel: usePersonalization ? user.experienceLevel : null,
      dietaryPreferences: usePersonalization ? user.dietaryPreferences : [],
      timeAvailability: usePersonalization ? user.timeAvailability : null
    },
    challengeActivity: usePersonalization ? {
      activeChallengeId: participation?.challengeId ?? null,
      participationStatus: participation?.status ?? null,
      totalCheckIns: checkIns.length,
      completedCheckIns: completed,
      partialCheckIns: partial,
      skippedCheckIns: skipped,
      lastCheckInAt: checkIns[0]?.checkInDate.toISOString() ?? null
    } : undefined,
    communityEngagement: usePersonalization ? {
      postsCount: community[0],
      reactionsGivenCount: community[1],
      reactionsReceivedCount: community[2],
      lastPostAt: community[3]?.createdAt.toISOString() ?? null
    } : undefined,
    purchaseHistory: usePersonalization ? {
      totalPurchases: purchaseStats._count._all,
      totalSpentCents: purchaseStats._sum.totalCents ?? 0,
      lastPurchaseAt: latestPurchase?.createdAt.toISOString() ?? null,
      topProductIds: recentPurchases.map((purchase) => purchase.productId)
    } : undefined
  });
}

async function saveAssistantConversation(options: {
  userId: string;
  conversationId?: string;
  prompt: string;
  response: string;
}): Promise<string> {
  const prisma = getPrismaClient();
  if (options.conversationId) {
    const conversation = await prisma.assistantConversation.findFirst({
      where: { id: options.conversationId, userId: options.userId },
      select: { id: true }
    });
    if (!conversation) throw new Error('Conversation not found.');

    const userMessageAt = new Date();
    const assistantMessageAt = new Date(userMessageAt.getTime() + 1);
    await prisma.$transaction([
      prisma.assistantMessage.create({
        data: { conversationId: conversation.id, role: 'USER', content: options.prompt, createdAt: userMessageAt }
      }),
      prisma.assistantMessage.create({
        data: { conversationId: conversation.id, role: 'ASSISTANT', content: options.response, createdAt: assistantMessageAt }
      }),
      prisma.assistantConversation.update({
        where: { id: conversation.id },
        data: { updatedAt: new Date() }
      })
    ]);
    return conversation.id;
  }

  const userMessageAt = new Date();
  const assistantMessageAt = new Date(userMessageAt.getTime() + 1);
  const conversation = await prisma.assistantConversation.create({
    data: {
      userId: options.userId,
      title: options.prompt.slice(0, 100),
      messages: {
        create: [
          { role: 'USER', content: options.prompt, createdAt: userMessageAt },
          { role: 'ASSISTANT', content: options.response, createdAt: assistantMessageAt }
        ]
      }
    },
    select: { id: true }
  });
  return conversation.id;
=======
async function persistAssistantRunOutput(params: {
  runId: string | null;
  conversationId: string;
  reply: string;
  cards: AssistantCard[];
  routedTo: string;
  output: unknown;
}): Promise<void> {
  if (!params.runId) {
    return;
  }

  try {
    const prisma = getPrismaClient();
    await prisma.agentRun.update({
      where: { id: params.runId },
      data: {
        output: JSON.parse(
          JSON.stringify({
            runtimeId: 'STEADYAI_INTERNAL',
            conversationId: params.conversationId,
            reply: params.reply,
            cards: params.cards,
            routedTo: params.routedTo,
            output: params.output
          })
        )
      }
    });
  } catch {
    // Best-effort persistence enrichment; must not interrupt assistant reply.
  }
}

function asRecord(value: unknown): Record<string, unknown> | null {
  if (!value || typeof value !== 'object' || Array.isArray(value)) {
    return null;
  }
  return value as Record<string, unknown>;
}

function extractRunConversationId(run: { input: unknown; output: unknown }): string | null {
  const inputObj = asRecord(run.input);
  const nestedInput = asRecord(inputObj?.input);
  if (typeof nestedInput?.conversationId === 'string' && nestedInput.conversationId.trim()) {
    return nestedInput.conversationId.trim();
  }
  if (typeof inputObj?.conversationId === 'string' && inputObj.conversationId.trim()) {
    return inputObj.conversationId.trim();
  }

  const outputObj = asRecord(run.output);
  if (typeof outputObj?.conversationId === 'string' && outputObj.conversationId.trim()) {
    return outputObj.conversationId.trim();
  }

  return null;
}

function extractUserMessage(run: { input: unknown }): string {
  const inputObj = asRecord(run.input);
  const nestedInput = asRecord(inputObj?.input);
  if (typeof nestedInput?.message === 'string' && nestedInput.message.trim()) {
    return nestedInput.message.trim();
  }
  if (typeof inputObj?.message === 'string' && inputObj.message.trim()) {
    return inputObj.message.trim();
  }
  return '';
}

function formatNutritionLogReply(log: AssistantNutritionLog): string {
  return `Logged ${log.mealText}. Estimated ${log.totals.calories} calories and ${log.totals.proteinG}g protein. Today you have ${log.todaySummary.entries} nutrition ${log.todaySummary.entries === 1 ? 'entry' : 'entries'} logged.`;
}

function extractAssistantReply(run: { output: unknown }): string {
  if (typeof run.output === 'string') {
    return run.output;
  }

  const outputObj = asRecord(run.output);
  if (!outputObj) {
    return '';
  }

  if (typeof outputObj.reply === 'string' && outputObj.reply.trim()) {
    return outputObj.reply;
  }
  if (typeof outputObj.text === 'string' && outputObj.text.trim()) {
    return outputObj.text;
  }
  if (typeof outputObj.lesson === 'string' && outputObj.lesson.trim()) {
    return outputObj.lesson;
  }

  const inner = asRecord(outputObj.output);
  if (!inner) {
    return '';
  }

  if (typeof inner.reply === 'string' && inner.reply.trim()) {
    return inner.reply;
  }
  if (typeof inner.text === 'string' && inner.text.trim()) {
    return inner.text;
  }
  if (typeof inner.lesson === 'string' && inner.lesson.trim()) {
    return inner.lesson;
  }
  if (Array.isArray(inner.exercises) && typeof inner.title === 'string') {
    return formatWorkoutReply(inner as unknown as AssistantWorkoutPlan);
  }
  if (Array.isArray(inner.options) && typeof inner.title === 'string') {
    return formatMealReply(inner as unknown as AssistantMealPlan);
  }
  if (typeof inner.mealText === 'string' && inner.totals && inner.todaySummary) {
    return formatNutritionLogReply(inner as unknown as AssistantNutritionLog);
  }

  return '';
}

function extractAssistantCards(run: { output: unknown }): AssistantCard[] | undefined {
  const outputObj = asRecord(run.output);
  if (!outputObj) {
    return undefined;
  }
  if (Array.isArray(outputObj.cards) && outputObj.cards.length > 0) {
    return outputObj.cards as AssistantCard[];
  }
  const inner = asRecord(outputObj.output);
  if (inner && Array.isArray(inner.cards) && inner.cards.length > 0) {
    return inner.cards as AssistantCard[];
  }
  return undefined;
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
}

export async function assistantRoutes(fastify: FastifyInstance): Promise<void> {
  fastify.get('/assistant/history', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });

    const conversation = await getPrismaClient().assistantConversation.findFirst({
      where: { userId: request.userId },
      orderBy: { updatedAt: 'desc' },
      select: {
        id: true,
        title: true,
        messages: {
          orderBy: { createdAt: 'desc' },
          take: 30,
          select: { id: true, role: true, content: true, createdAt: true }
        }
      }
    });

    return reply.send({
      conversation: conversation ? { ...conversation, messages: conversation.messages.reverse() } : null
    });
  });

  fastify.get('/assistant/conversations', { preHandler: authenticateRequest }, async (request, reply) => {
    if (!request.userId) return reply.status(401).send({ error: 'Unauthorized' });

    const conversations = await getPrismaClient().assistantConversation.findMany({
      where: { userId: request.userId },
      orderBy: { updatedAt: 'desc' },
      take: 5,
      select: {
        id: true,
        title: true,
        updatedAt: true,
        messages: {
          orderBy: { createdAt: 'desc' },
          take: 2,
          select: { role: true, content: true }
        }
      }
    });

    return reply.send({
      conversations: conversations.map((conversation) => ({
        id: conversation.id,
        title: conversation.title,
        updatedAt: conversation.updatedAt,
        preview: conversation.messages.find((message) => message.role === 'ASSISTANT')?.content
          ?? conversation.messages[0]?.content
          ?? ''
      }))
    });
  });

  fastify.post<{ Body: AssistantMessageBody }>(
    '/assistant/message',
    { preHandler: optionalAuthenticateRequest },
    async (request, reply) => {
    const message = typeof request.body?.message === 'string' ? request.body.message.trim() : '';
    if (!message) {
      return reply.status(400).send({ error: 'message is required' });
    }

    const requestedConversationId =
      typeof request.body?.conversationId === 'string' && request.body.conversationId.trim()
        ? request.body.conversationId.trim()
        : undefined;
    const conversationId =
      requestedConversationId ?? (request.userId ? `conv-${request.userId}` : `guest-${randomUUID()}`);

    try {
      const respond = async (payload: Record<string, unknown>) => {
        if (!request.userId) return reply.status(200).send(payload);
        try {
          const conversationId = await saveAssistantConversation({
            userId: request.userId,
            conversationId: request.body.conversationId,
            prompt: message,
            response: String(payload.reply ?? '')
          });
          return reply.status(200).send({ ...payload, conversationId });
        } catch (error) {
          request.log.error({ err: error }, 'Failed to persist assistant conversation');
          return reply.status(200).send({
            ...payload,
            persistenceWarning: 'This response could not be saved to conversation history.'
          });
        }
      };

      const route = pickAssistantRoute(message);
      const intent = detectAssistantIntent(message);
      const assistantContext = request.userId ? await buildAssistantContext(request.userId) : undefined;

      if (route.type === 'WORKOUT') {
        const run = await steadyAiInternalRuntime.runAgent<
          { message: string; intent: AssistantIntent; conversationId: string },
          AssistantWorkoutPlan
        >({
          agentId: route.toolName as AgentCapabilityId,
          userId: request.userId,
          input: { message, intent, conversationId },
          execute: async (context) => {
            await context.logEvent(AgentEventType.INFO, {
              message: 'Assistant routed request to workout coach',
              intent
            });

            const plan = buildWorkoutPlan(message);
            const [preferences, history7d, latestSession] = request.userId
              ? await Promise.all([
                  getWorkoutPreferences(request.userId).catch(() => null),
                  getWorkoutHistorySummary(request.userId, 7).catch(() => null),
                  getLatestWorkoutSessionInsight(request.userId).catch(() => null)
                ])
              : [null, null, null];

            await context.logEvent(AgentEventType.INFO, {
              message: 'Workout context resolved',
              hasPreferences: Boolean(preferences),
              sessions7d: history7d?.sessions ?? 0,
              latestFeedback: latestSession?.feedback ?? null
            });

            const preferredDuration =
              typeof preferences?.preferredDurationMinutes === 'number' ? preferences.preferredDurationMinutes : null;
            const preferredPlan = preferredDuration ? scaleWorkoutDuration(plan, preferredDuration) : plan;

            return {
              ...preferredPlan,
              exercises: await attachExerciseMedia(preferredPlan.exercises).catch(() => preferredPlan.exercises)
            };
          }
        });

        const plan = run.output;
        const responseText = formatWorkoutReply(plan);
        const cards = buildCards({
          reply: responseText,
          reasoning: [
            { title: 'Route', detail: 'Routed to workout coach because the prompt asked for exercise planning.' },
            { title: 'Plan', detail: `Built ${plan.exercises.length} exercises for about ${plan.estimatedTotalMin} minutes.` },
            { title: 'Safety', detail: 'Used low-impact substitutions when requested and included form cautions.' }
          ],
          route,
          intent
        });

<<<<<<< HEAD
        return respond({
=======
        await persistAssistantRunOutput({
          runId: run.runId,
          conversationId,
          reply: responseText,
          cards,
          routedTo: 'WORKOUT_COACH',
          output: plan
        });

        return reply.status(200).send({
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
          reply: responseText,
          conversationId,
          disclaimer: 'SteadyAI guidance is educational and supportive, not medical advice.',
          routedTo: 'WORKOUT_COACH',
          intent,
          toolInvocations: [route.toolName],
          agentRunId: run.runId,
          workoutPlan: plan,
          cards
        });
      }

      if (route.type === 'EDUCATOR') {
        const run = await steadyAiInternalRuntime.runAgent<
          { message: string; intent: AssistantIntent; conversationId: string },
          Awaited<ReturnType<typeof generateEducatorLesson>>
        >({
          agentId: route.toolName as AgentCapabilityId,
          userId: request.userId,
          input: { message, intent, conversationId },
          execute: async (context) => {
            await context.logEvent(AgentEventType.INFO, {
              message: 'Assistant routed request to educator flow',
              intent
            });
            return generateEducatorLesson({
              userQuestion: message,
              threadContext: ''
            });
          }
        });
        const lesson = run.output;
        const reasoning = [{ title: 'Route', detail: 'Routed to educator flow for evidence-oriented clarification.' }];
        const cards = buildCards({
          reply: lesson.lesson,
          reasoning,
          route,
          intent
        });
<<<<<<< HEAD
        return respond({
=======

        await persistAssistantRunOutput({
          runId: run.runId,
          conversationId,
          reply: lesson.lesson,
          cards,
          routedTo: 'EDUCATOR',
          output: lesson
        });

        return reply.status(200).send({
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
          reply: lesson.lesson,
          conversationId,
          disclaimer: lesson.disclaimer,
          routedTo: 'EDUCATOR',
          intent,
          toolInvocations: [route.toolName],
          agentRunId: run.runId,
          cards
        });
      }

      if (route.agentType === 'MEAL_PLANNER') {
        if (isNutritionLogRequest(message)) {
          if (!request.userId) {
            return reply.status(401).send({ error: 'Sign in is required to log nutrition.' });
          }

          const run = await steadyAiInternalRuntime.runAgent<
            { message: string; intent: AssistantIntent; conversationId: string; agentType: 'NUTRITION_LOG' },
            AssistantNutritionLog
          >({
            agentId: 'steadyai.nutrition_coach',
            userId: request.userId,
            input: { message, intent, conversationId, agentType: 'NUTRITION_LOG' },
            execute: async (context) => {
              await context.logEvent(AgentEventType.INFO, {
                message: 'Assistant routed request to nutrition logging flow',
                intent
              });

              const mealText = extractMealText(message) || message;
              const entry = await ingestNutrition({
                userId: request.userId!,
                inputType: NutritionInputType.TEXT,
                rawText: mealText,
                items: knownMealItems(mealText)
              });
              const todaySummary = await getNutritionSummaryToday(request.userId!);
              return {
                entryId: entry.id,
                mealText,
                consumedAt: entry.consumedAt.toISOString(),
                totals: {
                  calories: Math.round(entry.totalCalories ?? 0),
                  proteinG: Number(entry.totalProteinG ?? 0),
                  carbsG: Number(entry.totalCarbsG ?? 0),
                  fatG: Number(entry.totalFatG ?? 0)
                },
                todaySummary: {
                  calories: Math.round(todaySummary.calories),
                  proteinG: Number(todaySummary.proteinG.toFixed(1)),
                  carbsG: Number(todaySummary.carbsG.toFixed(1)),
                  fatG: Number(todaySummary.fatG.toFixed(1)),
                  entries: todaySummary.entries
                }
              };
            }
          });

          const nutritionLog = run.output;
          const responseText = formatNutritionLogReply(nutritionLog);
          const cards = buildCards({
            reply: responseText,
            reasoning: [
              { title: 'Saved', detail: 'This was treated as a nutrition log request, not a recipe request.' },
              { title: 'Estimate', detail: 'Nutrition totals are estimates based on the meal description.' }
            ],
            route,
            intent
          });

<<<<<<< HEAD
          return respond({
=======
          await persistAssistantRunOutput({
            runId: run.runId,
            conversationId,
            reply: responseText,
            cards,
            routedTo: 'NUTRITION_LOG',
            output: nutritionLog
          });

          return reply.status(200).send({
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
            reply: responseText,
            conversationId,
            disclaimer: 'SteadyAI nutrition estimates are educational and approximate, not medical advice.',
            routedTo: 'NUTRITION_LOG',
            intent,
            toolInvocations: ['steadyai.log_nutrition_intake'],
            agentRunId: run.runId,
            nutritionLog,
            cards
          });
        }

        const run = await steadyAiInternalRuntime.runAgent<
          { message: string; intent: AssistantIntent; agentType: AgentChatType; conversationId: string },
          AssistantMealPlan
        >({
          agentId: route.toolName as AgentCapabilityId,
          userId: request.userId,
          input: { message, intent, agentType: route.agentType, conversationId },
          execute: async (context) => {
            await context.logEvent(AgentEventType.INFO, {
              message: 'Assistant routed request to meal planning flow',
              intent,
              agentType: route.agentType
            });
            return await buildMealPlan(message, request.userId);
          }
        });

        const mealPlan = run.output;
        const responseText = formatMealReply(mealPlan);
        const cards = buildCards({
          reply: responseText,
          reasoning: [
            { title: 'Route', detail: 'Routed to nutrition support because the prompt asked for a meal idea.' },
            { title: 'Plan', detail: `Built ${mealPlan.options.length} practical meal options with calories and protein.` },
            { title: 'Visuals', detail: 'Included meal cards with food images and prep details.' }
          ],
          route,
          intent
        });

<<<<<<< HEAD
        return respond({
=======
        await persistAssistantRunOutput({
          runId: run.runId,
          conversationId,
          reply: responseText,
          cards,
          routedTo: route.agentType,
          output: mealPlan
        });

        return reply.status(200).send({
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
          reply: responseText,
          conversationId,
          disclaimer: 'SteadyAI guidance is educational and supportive, not medical advice.',
          routedTo: route.agentType,
          intent,
          toolInvocations: [route.toolName],
          agentRunId: run.runId,
          mealPlan,
          cards
        });
      }

      const run = await steadyAiInternalRuntime.runAgent<
        { message: string; intent: AssistantIntent; agentType: AgentChatType; conversationId: string },
        Awaited<ReturnType<typeof generateAgentChatReply>>
      >({
        agentId: route.toolName as AgentCapabilityId,
        userId: request.userId,
        input: { message, intent, agentType: route.agentType, conversationId },
        execute: async (context) => {
          await context.logEvent(AgentEventType.INFO, {
            message: 'Assistant routed request to internal agent flow',
            intent,
            agentType: route.agentType
          });
          return generateAgentChatReply(route.agentType, message, assistantContext);
        }
      });
      const result = run.output;
      const cards = buildCards({
        reply: result.text,
        reasoning: result.reasoning,
        route,
        intent
      });

<<<<<<< HEAD
      return respond({
=======
      await persistAssistantRunOutput({
        runId: run.runId,
        conversationId,
        reply: result.text,
        cards,
        routedTo: route.agentType,
        output: result
      });

      return reply.status(200).send({
>>>>>>> 4d2cb9908750e79a30afd711cfb360a92c98ec1c
        reply: result.text,
        conversationId,
        disclaimer: 'SteadyAI guidance is educational and supportive, not medical advice.',
        routedTo: route.agentType,
        intent,
        toolInvocations: [route.toolName],
        agentRunId: run.runId,
        cards
      });
    } catch (error) {
      request.log.error(error);
      return reply.status(400).send({ error: error instanceof Error ? error.message : 'Failed to process assistant message' });
    }
  }
  );

  // GET /assistant/history (Retrieve conversation history for Member & AI Coach)
  fastify.get<{ Querystring: AssistantHistoryQuery }>(
    '/assistant/history',
    { preHandler: optionalAuthenticateRequest },
    async (request, reply) => {
      const requestedConversationId =
        typeof request.query?.conversationId === 'string' && request.query.conversationId.trim()
          ? request.query.conversationId.trim()
          : undefined;
      const rawLimit = Number(request.query?.limit ?? 50);
      const limit = Number.isFinite(rawLimit) ? Math.max(1, Math.min(200, Math.floor(rawLimit))) : 50;

      const userId = request.userId;
      if (!userId) {
        const guestConvId = requestedConversationId ?? 'guest-session';
        return reply.status(200).send({
          conversationId: guestConvId,
          messages: [],
          conversation: {
            id: guestConvId,
            messages: []
          }
        });
      }

      const prisma = getPrismaClient();
      const defaultConvId = `conv-${userId}`;

      try {
        const runs = await prisma.agentRun.findMany({
          where: { userId },
          orderBy: { startedAt: 'asc' },
          take: requestedConversationId ? Math.max(limit, 200) : limit
        });

        const matchingRuns = requestedConversationId
          ? runs
              .filter((r) => {
                const runConvId = extractRunConversationId(r);
                if (runConvId) {
                  return runConvId === requestedConversationId;
                }
                return requestedConversationId === defaultConvId;
              })
              .slice(-limit)
          : runs;

        const messages: CanonicalHistoryMessage[] = [];
        let lastRunConvId: string | null = null;

        for (const r of matchingRuns) {
          const runConvId = extractRunConversationId(r);
          if (runConvId) {
            lastRunConvId = runConvId;
          }

          const userText = extractUserMessage(r);
          const assistantText = extractAssistantReply(r);
          const cards = extractAssistantCards(r);

          if (userText) {
            messages.push({
              id: `user-${r.id}`,
              role: 'user',
              content: userText,
              createdAt: r.startedAt.toISOString()
            });
          }
          if (assistantText) {
            messages.push({
              id: `assistant-${r.id}`,
              role: 'assistant',
              content: assistantText,
              createdAt: (r.endedAt || r.startedAt).toISOString(),
              ...(cards ? { cards } : {})
            });
          }
        }

        const resolvedConvId = requestedConversationId ?? lastRunConvId ?? defaultConvId;
        const legacyMessages = messages.map((m) => ({
          id: m.id,
          role: (m.role === 'user' ? 'USER' : 'ASSISTANT') as 'USER' | 'ASSISTANT',
          content: m.content,
          createdAt: m.createdAt,
          ...(m.cards ? { cards: m.cards } : {})
        }));

        return reply.status(200).send({
          conversationId: resolvedConvId,
          messages,
          conversation: {
            id: resolvedConvId,
            messages: legacyMessages
          }
        });
      } catch {
        const fallbackConvId = requestedConversationId ?? defaultConvId;
        return reply.status(200).send({
          conversationId: fallbackConvId,
          messages: [],
          conversation: {
            id: fallbackConvId,
            messages: []
          }
        });
      }
    }
  );
}
