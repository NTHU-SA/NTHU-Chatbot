"""English copy for registered command menus (title, description, action)."""

MENUS = {
    "menu.jobs": ("Campus jobs", "See campus job announcements.", "View jobs"),
    "affair.courses": ("Course search", "Look up courses offered by NTHU.", "Find courses"),
    "affair.aid": ("Student aid", "Open the NTHU student aid system.", "Open student aid"),
    "affair.clubs": ("Student clubs", "Browse the student club directory.", "Browse clubs"),
    "affair.directory": (
        "NTHU Mods service directory",
        "Browse campus service and contact information.",
        "Service directory",
    ),
    "affair.nanda": (
        "Nanda Campus services",
        "Find classroom information for Nanda Campus.",
        "View services",
    ),
    "info.jobs": ("Campus jobs", "See campus job announcements.", "View jobs"),
    "info.arts": ("Arts and culture", "See upcoming arts and cultural events.", "View events"),
    "info.events": (
        "Chumei event board",
        "Browse events at NTHU and NYCU.",
        "View events",
    ),
    "magic.share": (
        "Share the campus assistant",
        "Invite a friend to use the campus assistant.",
        "Share with a friend",
    ),
    "magic.story": ("Campus jokes", "Take a break with a joke.", "Read a joke"),
    "magic.fortune": (
        "Daily fortune",
        "See your fortune for today, just for fun.",
        "Read my fortune",
    ),
    "library.spaces": ("Library spaces", "Check available library spaces.", "View availability"),
    "library.news": ("Library news", "Read the latest library announcements.", "Read news"),
    "library.website": (
        "Library website",
        "Visit the NTHU Library website.",
        "Library website",
    ),
    "library.digital": (
        "Digital library",
        "Open the library's electronic resources.",
        "Digital library",
    ),
    "dining.random": (
        "Dining suggestion",
        "Get a random restaurant recommendation.",
        "Suggest a restaurant",
    ),
    "dining.directory": (
        "Dining directory",
        "Browse restaurants by building.",
        "Choose a building",
    ),
    "dining.days": (
        "Weekend dining",
        "Find restaurants open on Saturday or Sunday.",
        "Choose a day",
    ),
    "menu.transport": ("Transport", "Check campus transport.", "Open transport"),
    "menu.affair": ("Academic services", "Browse university services.", "View services"),
    "menu.map": ("Campus map", "Find a location on campus.", "Find a place"),
    "menu.magic": ("Magic Conch", "Read stories and daily fortunes.", "Open Magic Conch"),
}
MODULES = {
    "affair": "Academic services",
    "info": "Campus notices",
    "dining": "Dining",
    "library": "Library",
    "laundry": "Laundry",
    "magic": "Magic Conch",
    "menu": "Campus services",
    "sports": "Sports venues",
}


# 短選單用一句對話帶出選項，保留原有輪播給含圖片或多動作的選單。
MENU_PROMPTS = {
    "info": ("📌", "想找工讀，還是想看展？本汪幫你找！", "Looking for campus jobs or arts events?"),
    "library": (
        "📚",
        "想找位子、看消息，還是前往圖書館網站？",
        "Need a study spot, library news, or online resources?",
    ),
    "dining": (
        "🍜",
        "汪！想自己逛逛，還是交給本汪挑？",
        "Want to browse, or should I pick a spot for you?",
    ),
    "affair": ("🎓", "要辦什麼事？本汪幫你找好入口了。", "Which campus service do you need?"),
    "magic": ("🐚", "汪！今天想聽笑話，還是抽個籤？", "Fancy a joke or a fortune reading?"),
    "menu": ("🐾", "本汪在！今天想查什麼？", "Woof! What can I help you find?"),
}
