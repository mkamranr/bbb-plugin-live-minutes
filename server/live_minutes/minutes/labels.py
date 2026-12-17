"""Fixed document labels per language. Languages not listed use English labels
(the minutes text itself is still in the requested language). Contributions welcome."""

LABELS = {
    "en": {
        "minutes": "Meeting minutes", "draft": "Draft - the meeting is still in progress",
        "date": "Date", "time": "Time", "duration": "Duration", "minutes_unit": "min",
        "participants": "Participants", "objective": "Objective", "takeaways": "Key takeaways",
        "attendees": "Attendees", "topics": "Topics discussed", "outcome": "Outcome",
        "decisions": "Decisions", "condition": "Condition", "actions": "Action items", "owner": "Owner",
        "due": "Due", "pending": "Pending matters", "needed": "Needed", "next_meeting": "Next meeting",
        "log": "Discussion log", "insights": "Insights", "considerations": "Considerations",
        "questions": "Questions to settle", "agenda": "Proposed agenda", "glossary": "Glossary",
        "none": "None", "generated": "Generated automatically from the meeting transcript by Live Minutes. "
        "Check it before sharing.",
    },
    "ar": {
        "minutes": "محضر الاجتماع", "draft": "مسودة - الاجتماع ما زال منعقدًا",
        "date": "التاريخ", "time": "الوقت", "duration": "المدة", "minutes_unit": "دقيقة",
        "participants": "المشاركون", "objective": "الهدف", "takeaways": "أبرز النقاط",
        "attendees": "الحضور", "topics": "المواضيع التي نوقشت", "outcome": "النتيجة",
        "decisions": "القرارات", "condition": "الشرط", "actions": "المهام", "owner": "المسؤول",
        "due": "الموعد", "pending": "مسائل معلقة", "needed": "المطلوب", "next_meeting": "الاجتماع القادم",
        "log": "سجل النقاش", "insights": "ملاحظات تحليلية", "considerations": "اعتبارات",
        "questions": "أسئلة يجب حسمها", "agenda": "جدول أعمال مقترح", "glossary": "مسرد المصطلحات",
        "none": "لا يوجد", "generated": "أُعدّ هذا المحضر تلقائيًا من نص الاجتماع بواسطة Live Minutes. "
        "يُرجى مراجعته قبل مشاركته.",
    },
}


def labels(lang: str) -> dict:
    return LABELS.get(lang, LABELS["en"])
