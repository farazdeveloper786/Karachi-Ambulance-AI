"""
Medical knowledge base used by the agents.

Each emergency type maps to the hospital SPECIALTY that should receive the
patient, a priority, a "golden time" (minutes within which definitive care
matters most), the ambulance unit needed and basic first-aid guidance.
The Triage Agent's text classifier is trained from the symptom phrases below
(English + Roman Urdu).

First-aid lines are general public guidance only, not medical advice.
"""
from __future__ import annotations

SPECIALTIES = {
    "cardiology": "Cardiac care (cath lab / CCU)",
    "neurology": "Stroke & neuro care",
    "trauma": "Trauma & emergency surgery",
    "burns": "Burns unit",
    "maternity": "Obstetrics & labour room",
    "pediatrics": "Children's emergency",
    "pulmonology": "Chest & respiratory care",
    "toxicology": "Poison control",
    "rabies": "Anti-rabies vaccine & immunoglobulin",
    "nephrology": "Kidney & urology (dialysis)",
    "orthopedics": "Orthopaedics (bones & fractures)",
    "psychiatry": "Psychiatric emergency",
    "emergency": "General emergency (casualty)",
}

EMERGENCY_TYPES: dict[str, dict] = {
    "heart_attack": {
        "label": "Heart attack / chest pain", "icon": "heartbeat", "color": "#ef4444",
        "specialty": "cardiology", "priority": "P1", "golden_min": 90, "unit": "ALS",
        "why": "A cardiac centre can open the blocked artery (angioplasty) - every minute saves heart muscle.",
        "symptoms": ["chest pain", "heart attack", "pain in left arm", "sweating with chest pain", "chest tightness",
                     "cardiac arrest", "heart pain", "pressure in chest", "jaw pain and sweating",
                     "seene mein dard", "seene me dard", "dil ka dora", "dil ka daura", "dil mein dard", "seena dabna",
                     "baayen bazu mein dard", "pasina aur seene me dard", "dil ki dhadkan tez", "ghabrahat aur pasina"],
        "first_aid": ["Keep the patient sitting up and calm; loosen tight clothing.",
                      "If not allergic, give one adult aspirin to chew.",
                      "If they collapse and are not breathing, start CPR (hard, fast chest compressions)."],
    },
    "stroke": {
        "label": "Stroke / paralysis", "icon": "brain", "color": "#a855f7",
        "specialty": "neurology", "priority": "P1", "golden_min": 60, "unit": "ALS",
        "why": "Clot-busting treatment works only in the first hours - time is brain.",
        "symptoms": ["face drooping", "slurred speech", "one side weakness", "paralysis", "stroke", "cannot move arm",
                     "sudden confusion", "sudden severe headache", "loss of balance", "face tilted",
                     "chehra tehra", "zuban larkhara rahi", "falij", "faalij ka hamla", "aadha jism sun",
                     "haath nahi hil raha", "bolne mein mushkil", "achanak sar mein shadeed dard"],
        "first_aid": ["Note the exact time the symptoms started (FAST: Face, Arm, Speech, Time).",
                      "Do not give food, water or medicine by mouth.",
                      "If drowsy, lay them on their side in the recovery position."],
    },
    "road_accident": {
        "label": "Road accident / trauma", "icon": "car-crash", "color": "#f97316",
        "specialty": "trauma", "priority": "P1", "golden_min": 60, "unit": "ALS",
        "why": "The golden hour - severe injuries need a trauma team and surgery quickly.",
        "symptoms": ["road accident", "car accident", "bike accident", "hit by a car", "collision", "crash",
                     "head injury", "injured in accident", "motorcycle slipped", "bus accident", "run over",
                     "accident ho gaya", "gaari se takkar", "bike slip ho gayi", "sar pe chot", "zakhmi",
                     "rickshaw ulat gaya", "truck ne maar diya", "accident mein zakhmi"],
        "first_aid": ["Do not move the person if a neck or back injury is possible.",
                      "Press firmly on any bleeding with a clean cloth.",
                      "Keep them warm and talk to them until help arrives."],
    },
    "gunshot": {
        "label": "Gunshot / stab wound", "icon": "target", "color": "#dc2626",
        "specialty": "trauma", "priority": "P1", "golden_min": 45, "unit": "ALS",
        "why": "Penetrating wounds bleed internally - a trauma centre with surgeons is needed fast.",
        "symptoms": ["gunshot", "shot", "bullet wound", "stabbed", "knife wound", "firing", "aerial firing injury",
                     "goli lagi", "goli lag gayi", "firing mein zakhmi", "chaku mara", "chhuri lagi", "dakaiti mein goli"],
        "first_aid": ["Press hard on the wound with a cloth and keep pressing.",
                      "Do not remove any object stuck in the wound.",
                      "Lay the person flat and keep them still and warm."],
    },
    "burns": {
        "label": "Burns / fire", "icon": "flame", "color": "#f59e0b",
        "specialty": "burns", "priority": "P1", "golden_min": 120, "unit": "BLS",
        "why": "Burns need a dedicated burns unit for fluids, dressings and infection control.",
        "symptoms": ["burn", "burned", "fire", "caught fire", "gas cylinder blast", "boiling water burn", "acid attack",
                     "electric burn", "scalded", "jal gaya", "jal gayi", "aag lag gayi", "garam pani gir gaya",
                     "cylinder phat gaya", "tezab", "jhulas gaya"],
        "first_aid": ["Cool the burn under cool running water for 20 minutes.",
                      "Remove rings and tight items; do not peel off stuck clothing.",
                      "Cover loosely with cling film or a clean cloth - no ice, no toothpaste."],
    },
    "pregnancy": {
        "label": "Pregnancy / labour", "icon": "baby-carriage", "color": "#ec4899",
        "specialty": "maternity", "priority": "P2", "golden_min": 60, "unit": "BLS",
        "why": "A labour room with an obstetrician and newborn care is needed.",
        "symptoms": ["labour pain", "labor pains", "pregnant", "water broke", "delivery", "bleeding in pregnancy",
                     "contractions", "pregnancy emergency", "dard-e-zeh", "delivery ka waqt", "pani ki thaili phat gayi",
                     "hamal", "hamla khatoon", "zachgi", "pet mein dard pregnancy", "bacha hone wala hai"],
        "first_aid": ["Help her lie on her left side and stay calm.",
                      "Note the time between contractions.",
                      "If the baby is coming, support the head gently - do not pull."],
    },
    "child": {
        "label": "Child emergency", "icon": "mood-kid", "color": "#06b6d4",
        "specialty": "pediatrics", "priority": "P2", "golden_min": 60, "unit": "BLS",
        "why": "Children need child-size equipment and paediatric doctors.",
        "symptoms": ["child unconscious", "baby not feeding", "child high fever", "infant breathing fast", "child fits",
                     "baby", "newborn", "child vomiting", "dehydrated child", "bacha", "bachay ko bukhar",
                     "bacha behosh", "naya paida bacha", "bachay ko dast", "bachay ki saans tez", "bachi ro rahi"],
        "first_aid": ["Keep the child comfortable and do not over-wrap if feverish.",
                      "Give small sips of fluid if fully awake.",
                      "If not breathing, start child CPR."],
    },
    "breathing": {
        "label": "Breathing problem / asthma", "icon": "lungs", "color": "#3b82f6",
        "specialty": "pulmonology", "priority": "P1", "golden_min": 30, "unit": "ALS",
        "why": "Severe breathlessness needs oxygen and chest specialists.",
        "symptoms": ["shortness of breath", "cannot breathe", "asthma attack", "wheezing", "choking", "breathless",
                     "difficulty breathing", "inhaler not working", "saans phool rahi", "saans nahi aa rahi",
                     "dama", "dame ka dora", "saans lene mein mushkil", "gala band"],
        "first_aid": ["Sit the person upright and keep them calm.",
                      "Help them use their reliever (blue) inhaler if they have one.",
                      "Loosen tight clothing and get fresh air."],
    },
    "poisoning": {
        "label": "Poisoning / snake bite", "icon": "skull", "color": "#84cc16",
        "specialty": "toxicology", "priority": "P1", "golden_min": 60, "unit": "ALS",
        "why": "A poison control centre knows the antidote and can treat overdoses.",
        "symptoms": ["poison", "poisoning", "overdose", "swallowed tablets", "kerosene", "pesticide", "snake bite",
                     "food poisoning", "drank bleach", "zehar", "zehar kha liya", "goliyan kha li", "saanp ne kaat liya",
                     "keeray maar dawa", "mitti ka tel pee liya"],
        "first_aid": ["Do not make them vomit.",
                      "Keep the packet or bottle to show the doctors.",
                      "For snake bite: keep the limb still and below heart level."],
    },
    "dog_bite": {
        "label": "Dog bite (rabies risk)", "icon": "dog", "color": "#a16207",
        "specialty": "rabies", "priority": "P2", "golden_min": 180, "unit": "BLS",
        "why": "Rabies is preventable only with vaccine and immunoglobulin given early.",
        "symptoms": ["dog bite", "bitten by dog", "stray dog", "animal bite", "monkey bite", "cat bite",
                     "kutte ne kaat liya", "kutta kaat gaya", "kutte ka kaata", "awara kutta", "janwar ne kaata"],
        "first_aid": ["Wash the wound with soap and running water for 15 minutes.",
                      "Do not stitch or tightly cover the wound.",
                      "Go for the rabies vaccine the same day."],
    },
    "kidney": {
        "label": "Kidney / urinary emergency", "icon": "droplet", "color": "#14b8a6",
        "specialty": "nephrology", "priority": "P2", "golden_min": 120, "unit": "BLS",
        "why": "Kidney failure and stones need dialysis and urology care.",
        "symptoms": ["kidney pain", "kidney stone", "no urine", "dialysis patient", "kidney failure", "blood in urine",
                     "gurde mein dard", "pathri ka dard", "peshab band", "peshab mein khoon", "dialysis wala mareez"],
        "first_aid": ["Keep the patient lying comfortably.",
                      "Note when they last passed urine.",
                      "Bring their dialysis card or reports."],
    },
    "heat_stroke": {
        "label": "Heat stroke", "icon": "temperature-sun", "color": "#fb923c",
        "specialty": "emergency", "priority": "P1", "golden_min": 30, "unit": "BLS",
        "why": "Core temperature must come down immediately - the nearest emergency unit is best.",
        "symptoms": ["heat stroke", "very hot skin", "collapsed in heat", "sunstroke", "high body temperature",
                     "dizzy in heat", "loo lag gayi", "garmi lag gayi", "dhoop mein behosh", "garmi se behosh"],
        "first_aid": ["Move the person to shade or a cool room.",
                      "Cool them with water and fanning; ice packs on neck and armpits.",
                      "Give water only if fully conscious."],
    },
    "fracture": {
        "label": "Fracture / fall injury", "icon": "bone", "color": "#64748b",
        "specialty": "orthopedics", "priority": "P2", "golden_min": 120, "unit": "BLS",
        "why": "Broken bones need X-ray, alignment and an orthopaedic surgeon.",
        "symptoms": ["fracture", "broken leg", "broken arm", "fell from stairs", "fell from roof", "bone broken",
                     "ankle twisted badly", "haddi toot gayi", "seerhiyon se gir gaya", "chhat se gira", "taang toot gayi"],
        "first_aid": ["Keep the injured limb still; do not try to straighten it.",
                      "Support it with a rolled cloth or splint.",
                      "Apply a cold pack wrapped in cloth."],
    },
    "seizure": {
        "label": "Seizure / fits", "icon": "bolt", "color": "#8b5cf6",
        "specialty": "neurology", "priority": "P1", "golden_min": 60, "unit": "ALS",
        "why": "Long or repeated seizures need neurological care.",
        "symptoms": ["seizure", "fits", "convulsions", "epilepsy attack", "shaking and unconscious", "foaming at mouth",
                     "mirgi", "mirgi ka dora", "jhatke lag rahe", "daure par rahe", "munh se jhaag"],
        "first_aid": ["Do not hold them down or put anything in their mouth.",
                      "Cushion the head and move hard objects away.",
                      "Time the seizure; afterwards put them on their side."],
    },
    "mental_health": {
        "label": "Mental health crisis", "icon": "mood-sad", "color": "#0ea5e9",
        "specialty": "psychiatry", "priority": "P2", "golden_min": 120, "unit": "BLS",
        "why": "A psychiatric team can keep the person safe and treat the crisis.",
        "symptoms": ["suicidal", "self harm", "panic attack", "aggressive patient", "severe depression", "hallucinations",
                     "khudkushi", "khud ko nuqsan", "dimaghi halat kharab", "ghabrahat ka dora", "pagalpan ka dora"],
        "first_aid": ["Stay with the person and speak calmly.",
                      "Remove anything they could use to hurt themselves.",
                      "Do not leave them alone."],
    },
    "general": {
        "label": "General / other emergency", "icon": "first-aid-kit", "color": "#22c55e",
        "specialty": "emergency", "priority": "P3", "golden_min": 120, "unit": "BLS",
        "why": "The nearest emergency department can assess and stabilise.",
        "symptoms": ["feeling unwell", "high fever", "vomiting", "fainted", "weakness", "abdominal pain", "allergy",
                     "tabiyat kharab", "tez bukhar", "ulti", "chakkar", "kamzori", "pet mein dard"],
        "first_aid": ["Keep the patient comfortable and lying down.",
                      "Check breathing regularly.",
                      "Collect their medicines and reports."],
    },
}

FLAG_KEYWORDS = {
    "unconscious": ["unconscious", "not responding", "unresponsive", "fainted", "collapsed", "behosh", "hosh nahi",
                    "hosh mein nahi"],
    "not_breathing": ["not breathing", "stopped breathing", "no breathing", "no pulse", "cardiac arrest",
                      "saans nahi le raha", "saans nahi le rahi", "saans band", "nabz nahi"],
    "heavy_bleeding": ["heavy bleeding", "bleeding a lot", "lots of blood", "bleeding badly", "khoon beh raha",
                       "bohat khoon", "khoon nikal raha"],
}

FLAG_LABELS = {
    "unconscious": "Unconscious",
    "not_breathing": "Not breathing",
    "heavy_bleeding": "Heavy bleeding",
}

PRIORITY_LABEL = {"P1": "Critical", "P2": "Urgent", "P3": "Standard"}

EMERGENCY_NUMBERS = [
    {"name": "Rescue 1122", "number": "1122"},
    {"name": "Edhi Ambulance", "number": "115"},
    {"name": "Chhipa Ambulance", "number": "1020"},
    {"name": "Aman Ambulance", "number": "1021"},
    {"name": "Police", "number": "15"},
]


def public_types() -> list[dict]:
    out = []
    for key, t in EMERGENCY_TYPES.items():
        out.append({k: v for k, v in t.items() if k != "symptoms"} | {"key": key,
                   "specialty_label": SPECIALTIES[t["specialty"]], "priority_label": PRIORITY_LABEL[t["priority"]]})
    return out
