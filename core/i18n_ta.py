"""
Lightweight English <-> Tamil bilingual dictionary for THUNAIVAN UI.
Zero OS dependency on gettext/msgfmt so it works seamlessly on Windows and Render.
"""

TRANSLATIONS = {
    # Navigation & Portals
    'Live Help': 'நேரடி உதவி',
    'Home': 'முகப்பு',
    'Dashboard': 'முகப்புப் பலகை',
    'Community Board': 'சமூகப் பலகை',
    'Explore Help': 'உதவி தேடு',
    'Online Help': 'ஆன்லைன் உதவி',
    'Online & Skill Help': 'ஆன்லைன் & திறன் உதவி',
    'Post Standard Help': 'பொது உதவி கேள்',
    'My Activity': 'என் செயல்பாடுகள்',
    'Offer Help': 'உதவி செய்',
    'Request Help': 'உதவி கேள்',
    'Safety Centre': 'பாதுகாப்பு மையம்',
    'Safety & Settings': 'பாதுகாப்பு & அமைப்புகள்',
    'About Us': 'எங்களைப் பற்றி',
    'How It Works': 'செயல்படும் விதம்',
    'Community Impact': 'சமூக தாக்கம்',
    'My Impact & Reviews': 'என் தாக்கம் & மதிப்பீடுகள்',
    'Find Helpers': 'உதவியாளர்களைத் தேடு',
    'Helpers Directory': 'உதவியாளர்கள் பட்டியல்',
    'My Requests': 'என் கோரிக்கைகள்',
    'My Offers': 'என் உதவிகள்',
    'Messages': 'செய்திகள்',
    'Notifications': 'அறிவிப்புகள்',
    'My Profile': 'என் சுயவிவரம்',
    'Settings & Support': 'அமைப்புகள் & உதவி',
    'Login': 'உள்நுழைக',
    'Logout': 'வெளியேறு',
    'Join THUNAIVAN': 'துணைவனில் இணைக',
    'User Portal': 'பயனர் தளம்',
    'Admin Portal': 'நிர்வாக தளம்',
    'Overview': 'மேலோட்டம்',
    'Community': 'சமூகம்',
    'Help & Requests': 'உதவி & கோரிக்கைகள்',

    # Hero & Tagline
    'A community built on kindness, trust, and support.': 'அன்பு, நம்பிக்கை மற்றும் ஆதரவால் கட்டமைக்கப்பட்ட சமூகம்.',
    'Small Acts of Help. A World of Difference.': 'சிறிய உதவிகள், உலகில் பெரிய மாற்றத்தை உருவாக்கும்!',
    'Need a helping hand? Have something valuable to share? THUNAIVAN connects people who need help with people who are ready to help, making the world a kinder place, one helping hand at a time.': 'உதவி தேவையா? பகிரக்கூடிய திறமை உள்ளதா? உதவி தேவைப்படுபவர்களையும் உதவத் தயாராக இருப்பவர்களையும் துணைவன் ஒன்றிணைக்கிறது.',
    'Find Help': 'உதவி தேடு',
    'Request Live Help Now': 'இப்போது நேரடி உதவி கேள்',
    'Open Requests': 'திறந்த கோரிக்கைகள்',
    'Community Helpers': 'சமூக உதவியாளர்கள்',
    'Verified Completions': 'உறுதிப்படுத்தப்பட்ட உதவிகள்',
    'Countries Connected': 'இணைந்த நாடுகள்',

    # Quick Presets & Live Help
    'Quick Live Help Presets': 'விரைவு நேரடி உதவி வகைகள்',
    'Tap any preset to auto-fill in 1 click, then confirm your GPS pin.': 'ஒரு தட்டலில் விவரங்களை நிரப்பி உங்கள் GPS இடத்தை உறுதிப்படுத்தவும்.',
    'Go Live for 4 Hours': '4 மணி நேரம் நேரலையில் இரு',
    'Stop Live Mode': 'நேரலை நிலையை நிறுத்து',
    'Live for Nearby Help': 'அருகிலுள்ள உதவிக்குத் தயார்',
    'Install App & Phone Alerts': 'ஆப்பை நிறுவி அறிவிப்புகளை இயக்கு',
    'Share on WhatsApp': 'வாட்ஸ்அப்பில் பகிர்',
    'Allow Online Helpers Worldwide': 'உலகளாவிய ஆன்லைன் உதவியாளர்களை அனுமதி',
    'Safe Arrival Verification PIN': 'பாதுகாப்பான வருகை உறுதிப்படுத்தல் PIN',
    'Verify Helper Arrival PIN': 'உதவியாளர் வருகை PIN சரிபார்',
}


def get_request_lang(request):
    """Return active language code ('en' or 'ta')."""
    if request is None:
        return 'en'
    lang = getattr(request, 'session', {}).get('th_lang', 'en') if hasattr(request, 'session') else 'en'
    return 'ta' if lang == 'ta' else 'en'


def translate(text, lang='en'):
    """Translate text into Tamil when lang == 'ta', else return English original."""
    if lang == 'ta':
        return TRANSLATIONS.get(text, text)
    return text
