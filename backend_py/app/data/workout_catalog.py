from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class WorkoutExerciseTemplate:
    """Static workout exercise definition matching Node AssistantWorkoutExercise."""

    name: str
    duration_min: int
    reps: str
    note: str


@dataclass(frozen=True, slots=True)
class WorkoutPlanTemplate:
    """Static workout plan definition matching Node buildWorkoutPlan output."""

    title: str
    focus: str
    exercises: tuple[WorkoutExerciseTemplate, ...]


def _build_yoga(harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Gentle yoga and mobility"
        if easier
        else "Power yoga and deep stretching"
        if harder
        else "Yoga and flexibility"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Cat-Cow Stretch",
            duration_min=3,
            reps="10 slow cycles, syncing movement with breath",
            note="Inhale as you arch the back (cow), exhale as you round it (cat).",
        ),
        WorkoutExerciseTemplate(
            name="Downward Dog",
            duration_min=3,
            reps="4 holds of 45 seconds" if harder else "3 holds of 30 seconds",
            note="Press heels toward the floor and keep a long spine.",
        ),
        WorkoutExerciseTemplate(
            name="Warrior II \u2192 Reverse Warrior" if harder else "Warrior I",
            duration_min=4,
            reps="3 rounds of 30 seconds per side",
            note="Keep the front knee over the ankle and breathe steadily.",
        ),
        WorkoutExerciseTemplate(
            name="Seated Forward Fold",
            duration_min=3,
            reps="3 holds of 30 seconds",
            note="Hinge from the hips, not the lower back, and relax the neck.",
        ),
        WorkoutExerciseTemplate(
            name="Pigeon Pose" if harder else "Supine Twist",
            duration_min=4,
            reps="30\u201345 seconds each side",
            note=(
                "Support the hip with a folded blanket if needed."
                if harder
                else "Let gravity do the work; avoid forcing the rotation."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Savasana (Rest)",
            duration_min=5 if easier else 3,
            reps="Lie still and breathe deeply",
            note="Relax every muscle group and allow the body to integrate the session.",
        ),
    )
    return WorkoutPlanTemplate(title="Yoga & Flexibility Session", focus=focus, exercises=exercises)


def _build_hiit(harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Low-intensity interval training"
        if easier
        else "Advanced HIIT conditioning"
        if harder
        else "High-intensity interval training"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Jumping Jacks",
            duration_min=2,
            reps="30 seconds on, 10 seconds rest \u00d7 3",
            note="Warm up the whole body at a moderate pace.",
        ),
        WorkoutExerciseTemplate(
            name="Burpees" if harder else "Squat Jumps",
            duration_min=4,
            reps=(
                "40 seconds on, 20 seconds rest \u00d7 4"
                if harder
                else "30 seconds on, 15 seconds rest \u00d7 3"
            ),
            note=(
                "Land softly and go right into the next rep."
                if harder
                else "Land with soft knees and reset before the next jump."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Push-Up",
            duration_min=3,
            reps=(
                "40 seconds on, 20 seconds rest \u00d7 3"
                if harder
                else "30 seconds on, 15 seconds rest \u00d7 3"
            ),
            note="Maintain a rigid plank position throughout each rep.",
        ),
        WorkoutExerciseTemplate(
            name="Mountain Climbers" if harder else "High Knees",
            duration_min=3,
            reps="40 seconds on, 20 seconds rest \u00d7 3",
            note=(
                "Drive knees toward the chest as fast as form allows."
                if harder
                else "Pump arms and drive knees to hip height."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Alternating Reverse Lunges",
            duration_min=3,
            reps=(
                "40 seconds on, 20 seconds rest \u00d7 3"
                if harder
                else "30 seconds on, 15 seconds rest \u00d7 3"
            ),
            note="Stay tall and controlled even when fatigued.",
        ),
        WorkoutExerciseTemplate(
            name="Forearm Plank Hold",
            duration_min=3,
            reps="3 \u00d7 45 seconds" if harder else "3 \u00d7 30 seconds",
            note="Use the rest period to fully recover breathing before the next set.",
        ),
    )
    return WorkoutPlanTemplate(title="HIIT Circuit Workout", focus=focus, exercises=exercises)


def _build_cardio(harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Light aerobic conditioning"
        if easier
        else "Cardio endurance challenge"
        if harder
        else "Steady-state cardio session"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Brisk Walk or Light Jog",
            duration_min=5,
            reps="Warm-up pace for 5 minutes",
            note="Start easy and let heart rate rise gradually.",
        ),
        WorkoutExerciseTemplate(
            name="Run or Fast Jog Intervals" if harder else "Steady Jog or Brisk Walk",
            duration_min=6 if harder else 8,
            reps=(
                "1 min fast, 1 min easy \u00d7 3 rounds"
                if harder
                else "Continuous at conversational pace"
            ),
            note=(
                "You should be breathing hard but able to say short phrases."
                if harder
                else "Aim for a pace where you can still hold a conversation."
            ),
        ),
        WorkoutExerciseTemplate(
            name="High Knees",
            duration_min=3,
            reps="3 rounds of 30 seconds with 15 second rest",
            note="Drive knees up to hip height and pump arms for rhythm.",
        ),
        WorkoutExerciseTemplate(
            name="Jump Rope or Jumping Jacks" if harder else "Side Steps or Step Touch",
            duration_min=4,
            reps="3 rounds of 40 seconds",
            note="Keep energy up and maintain a steady rhythm.",
        ),
        WorkoutExerciseTemplate(
            name="Cool-Down Walk",
            duration_min=4,
            reps="Walk at easy pace",
            note="Gradually lower heart rate before stopping.",
        ),
        WorkoutExerciseTemplate(
            name="Standing Hamstring & Quad Stretch",
            duration_min=3,
            reps="30 seconds each muscle, each side",
            note="Never skip the cool-down stretch after cardio.",
        ),
    )
    return WorkoutPlanTemplate(title="Cardio Conditioning Workout", focus=focus, exercises=exercises)


def _build_back(no_equipment: bool, harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Beginner back strengthening"
        if easier
        else "Back strength and pulling power"
        if harder
        else "Back strength and posture"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Cat-Cow Warm-Up",
            duration_min=2,
            reps="10 slow cycles",
            note="Mobilize the whole spine before loading it.",
        ),
        WorkoutExerciseTemplate(
            name="Superman Hold" if no_equipment else "Dumbbell Row",
            duration_min=4,
            reps=(
                "4 sets of 12 reps per side"
                if harder
                else "3 sets of 8 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note=(
                "Squeeze the glutes and hold the top position for 2 seconds."
                if no_equipment
                else "Keep the back flat and elbow close to the body."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Reverse Snow Angel (Prone)",
            duration_min=3,
            reps="3 sets of 12 slow reps",
            note="Keep arms off the floor throughout; squeeze shoulder blades together.",
        ),
        WorkoutExerciseTemplate(
            name="Bodyweight Deadlift Hinge" if no_equipment else "Romanian Deadlift",
            duration_min=4,
            reps=(
                "4 sets of 12 reps"
                if harder
                else "3 sets of 8 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note="Hinge from hips with a flat back; feel the hamstrings stretch.",
        ),
        WorkoutExerciseTemplate(
            name="Pull-Up or Negative Pull-Up" if harder else "Inverted Row or Band Pull-Apart",
            duration_min=4,
            reps="3 sets of 6\u20138 reps" if harder else "3 sets of 12 reps",
            note=(
                "Focus on full range of motion and avoid swinging."
                if harder
                else "Squeeze the shoulder blades at the peak of the movement."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Child's Pose",
            duration_min=2,
            reps="Hold 30\u201345 seconds \u00d7 2",
            note="Decompress the spine and relax after the pulling work.",
        ),
    )
    return WorkoutPlanTemplate(title="Back Strengthening Workout", focus=focus, exercises=exercises)


def _build_upper_body(no_equipment: bool, harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Beginner upper body toning"
        if easier
        else "Upper body strength and muscle"
        if harder
        else "Upper body strength"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Arm Circles & Shoulder Rolls",
            duration_min=2,
            reps="20 circles each direction",
            note="Warm up the shoulder joints before loading them.",
        ),
        WorkoutExerciseTemplate(
            name="Wide-Grip Push-Up" if harder else "Standard Push-Up",
            duration_min=4,
            reps=(
                "4 sets of 12 reps"
                if harder
                else "3 sets of 6\u20138 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note="Use wall or incline if floor push-ups are too difficult.",
        ),
        WorkoutExerciseTemplate(
            name="Pike Push-Up (Shoulder Press)" if no_equipment else "Overhead Press",
            duration_min=4,
            reps=(
                "4 sets of 10 reps"
                if harder
                else "3 sets of 8 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note="Press directly overhead and avoid flaring the elbows excessively.",
        ),
        WorkoutExerciseTemplate(
            name="Diamond Push-Up" if no_equipment else "Tricep Dip",
            duration_min=3,
            reps=(
                "3 sets of 12 reps"
                if harder
                else "3 sets of 6 reps"
                if easier
                else "3 sets of 8 reps"
            ),
            note="Keep elbows close to the body and lower with control.",
        ),
        WorkoutExerciseTemplate(
            name="Doorframe Curl or Towel Curl" if no_equipment else "Bicep Curl",
            duration_min=3,
            reps=(
                "3 sets of 12 reps per side"
                if harder
                else "3 sets of 8 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note="Squeeze at the top and lower slowly to maximize muscle work.",
        ),
        WorkoutExerciseTemplate(
            name="Band Pull-Apart or Rear Delt Fly",
            duration_min=3,
            reps="3 sets of 15 reps",
            note="Pull the band or arms apart slowly to strengthen rear deltoids and improve posture.",
        ),
    )
    return WorkoutPlanTemplate(title="Upper Body Workout", focus=focus, exercises=exercises)


def _build_lower_body(low_impact: bool, harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Beginner leg toning"
        if easier
        else "Lower body strength and power"
        if harder
        else "Lower body strength"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Leg Swing & Hip Circle Warm-Up",
            duration_min=2,
            reps="10 swings each direction, each leg",
            note="Loosen the hips and knees before loading the lower body.",
        ),
        WorkoutExerciseTemplate(
            name="Jump Squat" if harder else "Bodyweight Box Squat" if low_impact else "Bodyweight Squat",
            duration_min=4,
            reps=(
                "4 sets of 15 reps"
                if harder
                else "3 sets of 10 reps"
                if easier
                else "3 sets of 12 reps"
            ),
            note=(
                "Land softly and immediately sink into the next rep."
                if harder
                else "Keep chest tall and push through mid-foot."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Step-Back Lunge" if low_impact else "Alternating Reverse Lunge",
            duration_min=4,
            reps=(
                "3 sets of 14 reps per side"
                if harder
                else "3 sets of 8 reps per side"
                if easier
                else "3 sets of 10 reps per side"
            ),
            note="Keep the front shin vertical and avoid the knee caving inward.",
        ),
        WorkoutExerciseTemplate(
            name="Glute Bridge",
            duration_min=3,
            reps=(
                "4 sets of 20 reps"
                if harder
                else "3 sets of 12 reps"
                if easier
                else "3 sets of 15 reps"
            ),
            note="Squeeze the glutes hard at the top and hold for 1 second.",
        ),
        WorkoutExerciseTemplate(
            name="Single-Leg Romanian Deadlift" if harder else "Standing Hamstring Curl",
            duration_min=4,
            reps="3 sets of 10 reps per side" if harder else "3 sets of 12 reps per side",
            note=(
                "Keep the hips square and the back flat throughout."
                if harder
                else "Use a wall for balance if needed."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Calf Raise",
            duration_min=2,
            reps="3 sets of 20 reps",
            note="Rise onto the balls of the feet fully and lower with control.",
        ),
    )
    return WorkoutPlanTemplate(title="Lower Body Workout", focus=focus, exercises=exercises)


def _build_core(harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Beginner core stability"
        if easier
        else "Advanced core strength"
        if harder
        else "Core strength and stability"
    )
    exercises = (
        WorkoutExerciseTemplate(
            name="Dead Bug",
            duration_min=3,
            reps="3 sets of 6 reps per side" if easier else "3 sets of 8 reps per side",
            note="Press the lower back into the floor the entire time and move slowly.",
        ),
        WorkoutExerciseTemplate(
            name="Hollow Body Hold" if harder else "Forearm Plank",
            duration_min=4,
            reps=(
                "4 sets of 30 seconds"
                if harder
                else "3 sets of 20 seconds"
                if easier
                else "3 sets of 30 seconds"
            ),
            note=(
                "Keep lower back pressed to the floor and arms extended."
                if harder
                else "Squeeze glutes and brace the core as if absorbing a punch."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Bicycle Crunch" if harder else "Crunch",
            duration_min=3,
            reps=(
                "3 sets of 20 reps"
                if harder
                else "3 sets of 10 reps"
                if easier
                else "3 sets of 15 reps"
            ),
            note="Exhale at the top of every crunch and avoid pulling the neck.",
        ),
        WorkoutExerciseTemplate(
            name="Side Plank",
            duration_min=3,
            reps=(
                "3 sets of 40 seconds each side"
                if harder
                else "3 sets of 20 seconds each side"
                if easier
                else "3 sets of 30 seconds each side"
            ),
            note="Stack the feet or drop the bottom knee for an easier version.",
        ),
        WorkoutExerciseTemplate(
            name="V-Up" if harder else "Leg Raise",
            duration_min=3,
            reps=(
                "3 sets of 12 reps"
                if harder
                else "3 sets of 8 reps"
                if easier
                else "3 sets of 10 reps"
            ),
            note=(
                "Keep the lower back pressed to the floor on the way down."
                if harder
                else "Lower the legs slowly and stop before the back arches."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Russian Twist",
            duration_min=3,
            reps=(
                "3 sets of 20 reps"
                if harder
                else "3 sets of 10 reps"
                if easier
                else "3 sets of 15 reps"
            ),
            note="Rotate from the waist, not just the arms, and keep feet off the ground for extra challenge.",
        ),
    )
    return WorkoutPlanTemplate(title="Core Workout", focus=focus, exercises=exercises)


def _build_default_full_body(low_impact: bool, harder: bool, easier: bool) -> WorkoutPlanTemplate:
    focus = (
        "Low-impact full-body consistency"
        if low_impact
        else "Strength and conditioning"
        if harder
        else "Full-body consistency"
    )
    base: list[WorkoutExerciseTemplate] = [
        WorkoutExerciseTemplate(
            name="March in Place" if low_impact else "Jumping Jacks",
            duration_min=3 if easier else 4,
            reps="Move at a steady pace" if easier else "Complete 60 total reps",
            note="Warm up at a controlled pace and keep breathing steady.",
        ),
        WorkoutExerciseTemplate(
            name="Bodyweight Box Squat" if low_impact else "Bodyweight Squat",
            duration_min=4,
            reps=(
                "4 sets of 15 reps"
                if harder
                else "3 sets of 10 reps"
                if easier
                else "3 sets of 12 reps"
            ),
            note="Keep chest upright and push through the heels.",
        ),
        WorkoutExerciseTemplate(
            name="Push-Up + Shoulder Tap" if harder else "Push-Up",
            duration_min=4,
            reps=(
                "4 sets of 10 reps"
                if harder
                else "3 sets of 6 reps"
                if easier
                else "3 sets of 8 reps"
            ),
            note="Use wall or incline push-ups if floor push-ups are too much.",
        ),
        WorkoutExerciseTemplate(
            name="Glute Bridge" if low_impact else "Reverse Lunge",
            duration_min=4,
            reps=(
                "3 sets of 14 reps per side"
                if harder
                else "3 sets of 8 reps per side"
                if easier
                else "3 sets of 10 reps per side"
            ),
            note=(
                "Drive through heels and squeeze glutes at the top."
                if low_impact
                else "Keep the front knee stable over mid-foot."
            ),
        ),
        WorkoutExerciseTemplate(
            name="Forearm Plank",
            duration_min=3 if easier else 4,
            reps=(
                "4 sets of 45 seconds"
                if harder
                else "3 sets of 20 seconds"
                if easier
                else "3 sets of 30 seconds"
            ),
            note="Brace the core and keep hips level.",
        ),
    ]
    if harder and not low_impact:
        base.append(
            WorkoutExerciseTemplate(
                name="Mountain Climbers",
                duration_min=3,
                reps="3 rounds of 30 seconds",
                note="Optional finisher for extra conditioning.",
            )
        )
    return WorkoutPlanTemplate(title="Today's Workout Plan", focus=focus, exercises=tuple(base))


def select_workout_plan_template(
    *,
    is_yoga: bool,
    is_hiit: bool,
    is_cardio: bool,
    is_back: bool,
    is_upper_body: bool,
    is_lower_body: bool,
    is_core: bool,
    low_impact: bool,
    no_equipment: bool,
    harder: bool,
    easier: bool,
) -> WorkoutPlanTemplate:
    """Select the matching static workout plan template with Node branch precedence."""
    if is_yoga:
        template = _build_yoga(harder, easier)
    elif is_hiit:
        template = _build_hiit(harder, easier)
    elif is_cardio:
        template = _build_cardio(harder, easier)
    elif is_back:
        template = _build_back(no_equipment, harder, easier)
    elif is_upper_body:
        template = _build_upper_body(no_equipment, harder, easier)
    elif is_lower_body:
        template = _build_lower_body(low_impact, harder, easier)
    elif is_core:
        template = _build_core(harder, easier)
    else:
        template = _build_default_full_body(low_impact, harder, easier)

    if not no_equipment:
        return template

    return WorkoutPlanTemplate(
        title=template.title,
        focus=template.focus,
        exercises=tuple(
            WorkoutExerciseTemplate(
                name=ex.name,
                duration_min=ex.duration_min,
                reps=ex.reps,
                note=f"{ex.note} No equipment required.",
            )
            for ex in template.exercises
        ),
    )
