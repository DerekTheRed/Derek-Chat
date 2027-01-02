"""What the about page says. Keep it up to date when something changes about what the server gets."""

SECTIONS = {
    "What the server can see": [
        "Your username, profile photo, privacy settings and the names of your devices",
        "Who you chat with, who's in your groups and who you've blocked",
        "When you send, edit, delete, read or react to something, and about how big it is",
        "When you're online or typing, and your IP address",
        "Who is in a call, for how long, who shares a screen, and in group calls who is talking",
    ],
    "What it can't see": [
        "Your messages, photos and files, or what the files are called",
        "Which emoji you reacted with",
        "What's said or shown in a call",
        "The names and photos of groups",
        "Your password, your account key or the keys of your chats",
    ],
    "What a malicious server could do": [
        "Pretend to be someone when you start a chat, or when someone joins a group, and read everything after that. "
        "Comparing safety numbers shows if it did.",
        "Hide, delay or delete messages, and stop calls from working",
        "Lie about names, profile photos, who's online or typing, what's been read, and who joined or left",
        "Ignore your blocks and privacy settings",
        "Keep what you've deleted, and a record of who talks to whom and when",
        "Try to guess your password, which works if it's a weak one. Your messages would still be locked.",
    ],
    "What it still couldn't do": [
        "Read chats after you've compared safety numbers and they matched",
        "Write messages as you, or change what someone wrote",
        "Pass off old messages or recorded calls as new ones",
        "Add someone to a group without the owner inviting them",
    ],
    "Good to know": [
        "Anyone you chat with can save or share what you send. People who join a group can read its older messages.",
        "Nobody can get a list of who uses a server, but anyone can check whether a username is taken",
        "Other people don't get your IP address from calls, because those go through the server",
        "Your keys are saved on this device without a password, so anyone who can open your files could read your chats",
        "On Android, if the server uses Google to wake up phones, Google can see when something arrives for you, but not "
        "who it's from or what it is",
        "If a chat's key leaks, its older messages can be read too",
        "Independent security experts haven't checked this app",
    ],
    "How to stay safe": [
        "Compare safety numbers in person or on a call outside of this app, then select Verify in the chat's info",
        "Use a long password that you don't use anywhere else",
        "Only use servers whose address starts with https://",
    ],
}
