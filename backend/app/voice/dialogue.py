"""Conservative, room-bound multi-turn planner. No catalog or image calls here."""
from dataclasses import dataclass, field
import re
import time
import uuid
import asyncio
from app.voice.grounding import Intent, local_parse, candidates, requirement, validated_selection, canonical, norm, ATTR, WORDS, VOCAB, phrase_matches, vocab_for
from app.shopping.replacement import CATEGORIES
from app.perception.editor import editor_index
from app.reasoning.design_intent import digest

SESSION_TTL=3600
NO_PREF={"any","anything","no preference","no specific preference","surprise me","skip","whatever","any style","any color","any material"}
BUDGET_RE=r"(?:under|below|within|up to|budget(?: of)?|₹|rs\.?|inr|maximum|max)\s*(\d[\d,]*)(?:\s*(?:rs\.?|rupees|inr|₹))?"
BUDGET_SUFFIX=r"(\d[\d,]*)\s*(?:rs\.?|rupees|inr|₹)"
def budget_of(text, bare=False):
    t=norm(text).strip(".!?")
    m=re.search(BUDGET_RE,t) or re.search(BUDGET_SUFFIX,t)
    if not m and bare:m=re.fullmatch(r"(\d[\d,]*)",t)
    if not m:return None
    value=int(m[1].replace(",",""))
    return value if 0<value<=10_000_000 else None

def translated_terms(text):
    t=norm(text).strip(".!?")
    exact={"ஆம்":"yes","ஆமாம்":"yes","விருப்பம் இல்லை":"no preference","கருப்பு":"black","வெள்ளை":"white","நவீன":"modern","இடது மூலை":"left corner","வலது மூலை":"right corner","தரை விளக்கு":"floor lamp","மேசை விளக்கு":"table lamp",
           "हाँ":"yes","हां":"yes","कोई पसंद नहीं":"no preference","काला":"black","सफेद":"white","आधुनिक":"modern","बायां कोना":"left corner","दायां कोना":"right corner","फ्लोर लैंप":"floor lamp","टेबल लैंप":"table lamp",
           "అవును":"yes","కుడి":"right","ఎడమ":"left","నలుపు":"black","తెలుపు":"white","ಹೌದು":"yes","ಎಡ":"left","ಬಲ":"right","ಕಪ್ಪು":"black","ഇടത്":"left","വലത്":"right","കറുപ്പ്":"black","হ্যাঁ":"yes","বাম":"left","ডান":"right","কালো":"black"}
    if t in exact:return exact[t]
    for a,b in sorted(VOCAB.items(),key=lambda p:-len(p[0])):
        t=re.sub(r"(?<!\w)"+re.escape(a)+r"(?!\w)",b,t)
    return t

@dataclass
class Conversation:
    owner:str
    room_key:str
    id:str=field(default_factory=lambda:uuid.uuid4().hex)
    touched:float=field(default_factory=time.monotonic)
    lock:asyncio.Lock=field(default_factory=asyncio.Lock)
    revision:int=0
    intent:Intent|None=None
    anchor:str=""
    style_known:bool=False
    budget_known:bool=False
    detail_known:bool=False
    blocked:bool=False
    stage:str="instruction"
    question:str="What would you like to remove or replace in this room?"
    products:list=field(default_factory=list)
    selected_product:str=""
    approved:bool=False
    messages:list=field(default_factory=list)
    options:list=field(default_factory=list)

    def forget_products(self):
        self.products=[];self.selected_product="";self.approved=False

    def tell(self,text):
        self.question=text
        self.messages.append({"role":"assistant","text":text})

    def say(self,text):
        self.messages.append({"role":"user","text":text})

    def reset(self,intent,style=False,budget=False):
        self.intent=intent;self.anchor="";self.style_known=style;self.budget_known=budget;self.detail_known=has_details(intent.attributes)
        self.forget_products()

def room_key(scene):
    return digest([scene.image_sha256,scene.model_dump(mode="json")])

def get_session(app,owner,scene,session_id,revision):
    store=getattr(app.state,"voice_dialogues",None)
    if store is None:
        store={};app.state.voice_dialogues=store
    now=time.monotonic()
    for k,v in list(store.items()):
        if not v.lock.locked() and now-v.touched>SESSION_TTL:del store[k]
    key=room_key(scene)
    if session_id:
        state=store.get(session_id)
        if state is None or state.owner!=owner:raise ValueError("Conversation expired or unavailable. Start a new chat.")
        if state.room_key!=key:raise ValueError("Conversation belongs to another room. Start a new chat.")
        if state.revision!=revision:raise ValueError("Conversation changed. Use the latest response or start a new chat.")
        return state
    state=Conversation(owner,key);store[state.id]=state
    return state

def advance(state,scene):
    """Compute the next missing decision; no guessing and no external requests."""
    state.options=[]
    i=state.intent
    if i is None or i.action=="clarify" or not i.target:
        state.stage="instruction";return i.question if i and i.question else "Which object should I remove or replace? Tell me its location too."
    opts,msg=candidates(scene,i);state.options=opts
    if not opts:
        state.anchor="";state.stage="target";return msg+" Tell me the correct object or location, or start a new instruction."
    if state.anchor not in {o["id"] for o in opts}:state.anchor=""
    if not state.anchor:
        if len(opts)==1:state.anchor=opts[0]["id"]
        else:
            state.stage="target"
            return "Which exact object? "+ "; ".join(f"{n+1}. {o['category']} ({o['location']})" for n,o in enumerate(opts))+". Choose below or describe its location."
    if i.action=="replace":
        if not i.replacement or canonical(i.replacement) not in {*CATEGORIES,"lamp"}:
            state.stage="replacement";return "What should replace it? For example, a floor lamp, chair, side table, or another supported product."
        if canonical(i.replacement)=="lamp":
            state.stage="replacement";return "Would you like a floor lamp or a table lamp?"
        if not state.style_known:
            state.stage="style";return "What kind of look do you prefer? Tell me the style, color, material or features, or say no preference."
        if not state.detail_known:
            state.stage="features";return "Any preferred color, material or feature? For example black, brass, warm LED, adjustable — or no preference."
        if not state.budget_known:
            state.stage="budget";return "What is your maximum Amazon budget in rupees? You can also choose the ₹5,000 limit."
    try:
        option,selection,mask,meta=validated_selection(scene,i,state.anchor)
    except ValueError as exc:
        state.anchor="";state.stage="target";return str(exc)+" Choose a different object or revise the request."
    try:
        req=requirement(scene,i,option) if i.action=="replace" else None
    except ValueError as exc:
        state.stage="style";state.style_known=False;return str(exc)+" Please simplify the requested product preferences."
    state.stage="review"
    return ("Review the highlighted target and linked objects. " +
            (f"I will search Amazon India for {req.search_query}, up to ₹{req.maximum_budget_inr:,}. Confirm to search." if req else "Confirm to remove exactly the highlighted objects."))

def exact_target(state,text,entries):
    """A number is a displayed option, not a model-generated object ID."""
    t=translated_terms(text)
    m=re.fullmatch(r"(?:option\s+|number\s+)?(\d+)",t)
    if m:
        n=int(m[1])
        if 1<=n<=len(state.options):return state.options[n-1]["id"]
        return None
    return None

STYLE_WORDS={"beautiful","modern","minimalist","traditional","vintage","decorative","simple","elegant","industrial"}
ATTR_GROUPS=[STYLE_WORDS, {"white","black","blue","green","red","brown","gold","golden","silver","beige","grey","gray","pink","yellow","orange"},
             {"wooden","wood","metal","brass","ceramic","glass","fabric","bamboo","rattan","marble","cotton"},
             {"small","large","tall"}, {"round","square"}]
def merge_preferences(old,new):
    # A correction changes the same attribute family without forgetting other choices.
    clear=set().union(*(group for group in ATTR_GROUPS if set(new)&group))
    return list(dict.fromkeys([a for a in old if a not in clear]+new))
def has_details(attrs):
    return any(x not in STYLE_WORDS for x in attrs)
def preference_tokens(text):
    t=norm(text).strip(".!?")
    if t in NO_PREF:return []
    t=re.sub(r"\b(?:i want|i prefer|make it|it should be|with|in|a|an|the|and|please|prefer|style|color|colour|material|features?)\b"," ",t)
    words=re.findall(r"[a-z]+",t)
    if words and len(set(words))<=8 and all(w in ATTR for w in words) and not re.search(r"[^a-z\s,.-]",t):return list(dict.fromkeys(words))
    return None

def initial_parse(text,entries):
    i=local_parse(text,entries)
    if i:return i
    # Missing product type: parse only target without assuming a substitute.
    t=norm(text).strip(".!?")
    m=re.fullmatch(r"(?:(?:can|could|would) (?:you|u) |please |i want to )*(replace|swap|change) (.+)",t)
    if m and not re.search(r"\b(?:with|to|for|and|or)\b",m[2]):
        p=local_parse("remove "+m[2],entries)
        if p:return p.model_copy(update={"action":"replace"})
    return None

def local_turn(state,text,entries):
    """Return True only when the whole reply is understood. Otherwise use semantic resolver."""
    t=translated_terms(text)
    i=initial_parse(text,entries)
    if i:
        state.reset(i,bool(i.attributes),budget_of(text) is not None)
        return True
    if state.intent is None or state.intent.action=="clarify":return False
    i=state.intent
    if state.stage=="target":
        anchor=exact_target(state,text,entries)
        if anchor:
            state.anchor=anchor;return True
        # Spatial phrase only: retain original target, action, replacement, style, budget.
        tail=re.sub(r"^(?:the |one |the one |it is |it's )+","",t)
        p=local_parse("remove "+i.target+" "+tail,entries)
        if p:
            state.intent=i.model_copy(update={k:getattr(p,k) for k in ("horizontal","vertical","corner","relation","reference","scope")})
            state.anchor="";state.forget_products();return True
    if i.action=="replace":
        if state.stage in {"products","product_review","done","review"} and t in {"cheaper","show cheaper options","less expensive","lower budget"}:
            state.budget_known=False;state.forget_products();return True
        # A short reply can combine product type, style and a numeric budget.
        if state.stage in {"replacement","style","features","budget","review","products","product_review","done"}:
            # Never silently discard "not", unsupported or ambiguous qualifiers.
            clean=re.sub(r"^(?:actually |instead |i want |i prefer |make it |change it to |how about |show me |find me )+","",t)
            bare=state.stage=="budget"
            b=budget_of(clean,bare)
            budget_only=bool(re.fullmatch(BUDGET_RE+"|"+BUDGET_SUFFIX+r"|\d[\d,]*",clean))
            if b is not None and budget_only:
                state.intent=i.model_copy(update={"budget":b});state.budget_known=True;state.forget_products();return True
            if state.stage=="budget" and clean in {"default","default budget","use default","no preference","skip"}:
                state.intent=i.model_copy(update={"budget":5000});state.budget_known=True;state.forget_products();return True
            bm=re.search(BUDGET_RE+r"$",clean) or re.search(BUDGET_SUFFIX+r"$",clean)
            if bm:
                if b is None:return False
                clean=clean[:bm.start()].strip(" ,")
            hits=phrase_matches(clean,WORDS)
            if len(hits)==1:
                a,z,cat=hits[0]
                if cat not in {*CATEGORIES,"lamp"}:return False
                remaining=(clean[:a]+" "+clean[z:]).strip()
                attrs=preference_tokens(remaining) if remaining else None
                if remaining and attrs is None:return False
                # A changed product category invalidates old product-specific preferences.
                update={"replacement":cat}
                if cat!=i.replacement and attrs is None:update["attributes"]=[];state.style_known=False;state.detail_known=False
                if attrs is not None:update["attributes"]=attrs;state.style_known=True;state.detail_known=has_details(attrs)
                if b is not None:update["budget"]=b;state.budget_known=True
                state.intent=i.model_copy(update=update);state.forget_products();return True
            attrs=preference_tokens(clean)
            if attrs is not None and (state.stage!="replacement"):
                if state.stage=="features":
                    update={"attributes":merge_preferences(i.attributes,attrs)}
                    state.detail_known=True
                else:
                    update={"attributes":merge_preferences(i.attributes,attrs) if attrs else []}
                    if has_details(attrs) or (not attrs and state.stage!="style"):state.detail_known=True
                if len(update["attributes"])>8:return False
                if b is not None:update["budget"]=b;state.budget_known=True
                state.intent=i.model_copy(update=update);state.style_known=True;state.forget_products();return True
    return False

def quick_replies(state):
    if state.stage=="replacement":
        cats=["floor lamp","table lamp"] if state.intent and state.intent.replacement=="lamp" else ["floor lamp","table lamp","chair","side table","rug","vase"]
        return [{"text":x,"value":x} for x in cats]
    if state.stage=="style":return [{"text":x,"value":x} for x in ("Modern","Traditional","Minimalist","Wooden","Black","No preference")]
    if state.stage=="features":return [{"text":x,"value":x} for x in ("Black","White","Brass","Wooden","Warm LED","Adjustable","No preference")]
    if state.stage=="budget":return [{"text":f"₹{n:,}","value":str(n)} for n in (1000,2000,3000,5000)]
    return []

# Common questions are deterministic and translated, so voice dialogue does not
# consume an LLM request just to phrase a prompt. Product names remain as listed.
QUESTIONS={
 "ta": ["எந்தப் பொருளை மாற்ற அல்லது அகற்ற விரும்புகிறீர்கள்?", "எந்தப் பொருள்? கீழே தேர்வு செய்யுங்கள் அல்லது அதன் இடத்தைக் கூறுங்கள்.", "அதற்குப் பதிலாக என்ன வேண்டும்? தரை விளக்கா, மேசை விளக்கா அல்லது வேறு பொருளா?", "எந்த ஸ்டைல் விருப்பம்? நவீனம், பாரம்பரியம் அல்லது விருப்பம் இல்லை என்று சொல்லுங்கள்.", "நிறம், பொருள் அல்லது சிறப்பு வசதி ஏதாவது வேண்டுமா? விருப்பம் இல்லை என்றும் சொல்லலாம்.", "அதிகபட்ச பட்ஜெட் எத்தனை ரூபாய்?", "தேர்ந்தெடுத்த பொருளையும் திட்டத்தையும் சரிபார்த்து உறுதிப்படுத்துங்கள்."],
 "hi": ["आप किस वस्तु को हटाना या बदलना चाहते हैं?", "कौन सी वस्तु? नीचे चुनें या उसकी जगह बताएं।", "उसकी जगह क्या चाहिए? फ्लोर लैंप, टेबल लैंप या कोई और वस्तु?", "कौन सी शैली पसंद है? आधुनिक, पारंपरिक या कोई पसंद नहीं?", "कोई रंग, सामग्री या विशेष सुविधा चाहिए?", "आपका अधिकतम बजट कितने रुपये है?", "चुनी गई वस्तु और योजना देखकर पुष्टि करें।"],
 "te": ["ఏ వస్తువును తీసివేయాలి లేదా మార్చాలి?", "ఏ వస్తువు? కింద ఎంచుకోండి లేదా దాని స్థానాన్ని చెప్పండి.", "దానికి బదులుగా ఏమి కావాలి? ఫ్లోర్ ల్యాంప్, టేబుల్ ల్యాంప్ లేదా మరో వస్తువు?", "మీకు ఏ శైలి ఇష్టం?", "రంగు, పదార్థం లేదా ప్రత్యేక ఫీచర్ కావాలా?", "మీ గరిష్ఠ బడ్జెట్ ఎన్ని రూపాయలు?", "ఎంచుకున్న వస్తువు మరియు ప్రణాళికను పరిశీలించి నిర్ధారించండి."],
 "kn": ["ಯಾವ ವಸ್ತುವನ್ನು ತೆಗೆದುಹಾಕಬೇಕು ಅಥವಾ ಬದಲಾಯಿಸಬೇಕು?", "ಯಾವ ವಸ್ತು? ಕೆಳಗೆ ಆಯ್ಕೆ ಮಾಡಿ ಅಥವಾ ಅದರ ಸ್ಥಳವನ್ನು ಹೇಳಿ.", "ಅದರ ಬದಲಿಗೆ ಏನು ಬೇಕು? ಫ್ಲೋರ್ ಲ್ಯಾಂಪ್, ಟೇಬಲ್ ಲ್ಯಾಂಪ್ ಅಥವಾ ಬೇರೆ ವಸ್ತು?", "ಯಾವ ಶೈಲಿ ನಿಮಗೆ ಇಷ್ಟ?", "ಬಣ್ಣ, ವಸ್ತು ಅಥವಾ ವಿಶೇಷ ಸೌಲಭ್ಯ ಬೇಕೇ?", "ನಿಮ್ಮ ಗರಿಷ್ಠ ಬಜೆಟ್ ಎಷ್ಟು ರೂಪಾಯಿ?", "ಆಯ್ಕೆ ಮತ್ತು ಯೋಜನೆಯನ್ನು ಪರಿಶೀಲಿಸಿ ದೃಢೀಕರಿಸಿ."],
 "ml": ["ഏത് വസ്തുവാണ് നീക്കുകയോ മാറ്റുകയോ ചെയ്യേണ്ടത്?", "ഏത് വസ്തു? താഴെ തിരഞ്ഞെടുക്കുക അല്ലെങ്കിൽ സ്ഥാനം പറയുക.", "പകരം എന്താണ് വേണ്ടത്? ഫ്ലോർ ലാമ്പ്, ടേബിൾ ലാമ്പ് അല്ലെങ്കിൽ മറ്റൊരു വസ്തു?", "ഏത് ശൈലിയാണ് ഇഷ്ടം?", "നിറം, മെറ്റീരിയൽ അല്ലെങ്കിൽ പ്രത്യേക സൗകര്യം വേണോ?", "പരമാവധി ബജറ്റ് എത്ര രൂപയാണ്?", "തിരഞ്ഞെടുത്ത വസ്തുവും പദ്ധതിയും പരിശോധിച്ച് സ്ഥിരീകരിക്കുക."],
 "bn": ["কোন বস্তুটি সরাতে বা বদলাতে চান?", "কোন বস্তুটি? নিচে বেছে নিন বা অবস্থান বলুন।", "তার বদলে কী চান? ফ্লোর ল্যাম্প, টেবিল ল্যাম্প, নাকি অন্য কিছু?", "কোন স্টাইল পছন্দ?", "কোনো রং, উপাদান বা বিশেষ সুবিধা চান?", "সর্বোচ্চ বাজেট কত টাকা (ভারতীয় রুপি)?", "নির্বাচিত বস্তু ও পরিকল্পনা দেখে নিশ্চিত করুন।"],
 "tanglish":["Entha object-a remove illa replace panna vendum?", "Entha object? Keezha select pannunga illa location sollunga.", "Athukku badhila enna vendum? Floor lamp-ah, table lamp-ah, vera product-ah?", "Entha style pudikkum? Modern, traditional or no preference?", "Color, material, feature preference irukka?", "Maximum budget evlo rupees?", "Highlighted object-um plan-um check panni confirm pannunga."],
 "hinglish":["Kaunsi cheez hatani ya badalni hai?", "Kaunsi cheez? Neeche choose karein ya location batayein.", "Uski jagah kya chahiye? Floor lamp, table lamp ya kuch aur?", "Kaunsi style pasand hai?", "Koi colour, material ya feature chahiye?", "Maximum budget kitne rupaye hai?", "Highlighted object aur plan check karke confirm karein."],
}
def localize_question(state,message,language):
    variants=QUESTIONS.get(language)
    stages=["instruction","target","replacement","style","features","budget","review"]
    if not variants or state.stage not in stages:return message
    # Preserve the exact English plan, option identities and grounding explanation
    # alongside the native-language question; no invented translations of listings.
    return variants[stages.index(state.stage)]+"\n"+message
