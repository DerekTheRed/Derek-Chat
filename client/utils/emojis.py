"""The emoji picker's list, and a check for whether some text is one emoji."""
import re

_PART = ("[\\u00a9\\u00ae\\u203c\\u2049\\u2122\\u2139\\u2194-\\u21aa\\u231a-\\u23ff\\u24c2\\u25aa-\\u27bf"
         "\\u2934\\u2935\\u2b00-\\u2bff\\u3030\\u303d\\u3297\\u3299\\U0001f000-\\U0001f1e5\\U0001f200-\\U0001f3fa"
         "\\U0001f400-\\U0001faff][\\ufe0f\\U0001f3fb-\\U0001f3ff]?(?:[\\U000e0020-\\U000e007e]{1,8}\\U000e007f)?")
_ONE = re.compile(f"(?:[\\U0001f1e6-\\U0001f1ff]{{2}}|[0-9#*]\\ufe0f?\\u20e3|{_PART}(?:\\u200d{_PART}){{0,4}})")


def is_emoji(text):
    """True for exactly one emoji, including flags, skin tones and combined ones."""
    return isinstance(text, str) and _ONE.fullmatch(text) is not None


# Each line is an emoji, a space, then the words that find it
EMOJIS = [line.split(" ", 1) for line in """\
👍 thumbs up sign yes like
❤️ heavy black heart red love red
😂 face with tears of joy laugh lol
😮 face with open mouth wow surprised
😢 crying face sad
🙏 person with folded hands please thanks pray
🔥 fire lit
🎉 party popper celebrate congrats
😀 grinning face
😁 grinning face with smiling eyes beaming
😃 smiling face with open mouth grinning big eyes
😄 smiling face with open mouth and smiling eyes grinning
😅 smiling face with open mouth and cold sweat grinning
😆 smiling face with open mouth and tightly-closed eyes grinning squinting laugh
😇 smiling face with halo
😈 smiling face with horns
😉 winking face
😊 smiling face with smiling eyes
😋 face savouring delicious food savoring
😌 relieved face
😍 smiling face with heart-shaped eyes heart
😎 smiling face with sunglasses
😏 smirking face
😐 neutral face
😑 expressionless face
😒 unamused face
😓 face with cold sweat downcast
😔 pensive face
😕 confused face
😖 confounded face
😗 kissing face
😘 face throwing a kiss blowing
😙 kissing face with smiling eyes
😚 kissing face with closed eyes
😛 face with stuck-out tongue
😜 face with stuck-out tongue and winking eye
😝 face with stuck-out tongue and tightly-closed eyes squinting
😞 disappointed face
😟 worried face
😠 angry face
😡 pouting face angry mad
😣 persevering face
😤 face with look of triumph steam from nose
😥 disappointed but relieved face sad
😦 frowning face with open mouth
😧 anguished face
😨 fearful face
😩 weary face
😪 sleepy face
😫 tired face
😬 grimacing face
😭 loudly crying face cry sad
😮‍💨 face with open mouth dash symbol
😯 hushed face
😰 face with open mouth and cold sweat anxious
😱 face screaming in fear
😲 astonished face
😳 flushed face
😴 sleeping face
😵 dizzy face
😵‍💫 dizzy face dizzy symbol
😶 face without mouth
😶‍🌫️ face without mouth fog
😷 face with medical mask
😸 grinning cat face with smiling eyes
😹 cat face with tears of joy
😺 smiling cat face with open mouth grinning
😻 smiling cat face with heart-shaped eyes heart
😼 cat face with wry smile
😽 kissing cat face with closed eyes
😾 pouting cat face
😿 crying cat face
🙀 weary cat face
🙁 slightly frowning face
🙂 slightly smiling face
🙂‍↔️ slightly smiling face left right arrow
🙂‍↕️ slightly smiling face up down arrow
🙃 upside-down face upside down
🙄 face with rolling eyes
🤐 zipper-mouth face zipper mouth
🤑 money-mouth face money mouth
🤒 face with thermometer
🤓 nerd face
🤔 thinking face
🤕 face with head-bandage head bandage
🤖 robot face
🤗 hugging face
🤠 face with cowboy hat
🤡 clown face
🤢 nauseated face
🤣 rolling on the floor laughing laugh lol
🤤 drooling face
🤥 lying face
🤦 face palm person facepalming
🤦‍♂️ man facepalming
🤦‍♀️ woman facepalming
🤧 sneezing face
🤨 face with one eyebrow raised
🤩 grinning face with star eyes struck
🤪 grinning face with one large and one small eye zany
🤫 face with finger covering closed lips shushing
🤬 serious face with symbols covering mouth on
🤭 smiling face with smiling eyes and hand covering mouth over
🤮 face with open mouth vomiting
🤯 shocked face with exploding head
🥰 smiling face with smiling eyes and three hearts 3
🥱 yawning face
🥲 smiling face with tear
🥳 face with party horn and party hat partying
🥴 face with uneven eyes and wavy mouth woozy
🥵 overheated face hot
🥶 freezing face cold
🥷 ninja
🥸 disguised face
🥹 face holding back tears
🥺 face with pleading eyes
🫠 melting face
🫡 saluting face salute
🫢 face with open eyes and hand over mouth
🫣 face with peeking eye
🫤 face with diagonal mouth
🫥 dotted line face
🫦 biting lip
🫧 bubbles
🫨 shaking face
🫩 face with bags under eyes tired
☹️ white frowning face
☺️ white smiling face
👹 japanese ogre
👺 japanese goblin
👻 ghost
👼 baby angel
👽 extraterrestrial alien
👾 alien monster
👿 imp angry face with horns
💀 skull dead
💓 beating heart
💔 broken heart
💕 two hearts
💖 sparkling heart
💗 growing heart
💘 heart with arrow
💙 blue heart
💚 green heart
💛 yellow heart
💜 purple heart
💝 heart with ribbon
💞 revolving hearts
💟 heart decoration
❣️ heavy heart exclamation mark ornament
❤️‍🔥 heavy black heart fire
❤️‍🩹 heavy black heart adhesive bandage
🖤 black heart
🤍 white heart
🤎 brown heart
🤏 pinching hand
🧡 orange heart
🩵 light blue heart
🩶 grey heart
🩷 pink heart
👆 white up pointing backhand index
👇 white down pointing backhand index
👈 white left pointing backhand index
👉 white right pointing backhand index
👊 fisted hand sign oncoming fist
👋 waving hand sign
👌 ok hand sign
👎 thumbs down sign no dislike
👏 clapping hands sign
👐 open hands sign
🤘 sign of the horns
🤙 call me hand
🤚 raised back of hand
🤛 left-facing fist left facing
🤜 right-facing fist right facing
🤝 handshake
🤞 hand with index and middle fingers crossed
🤟 i love you hand sign gesture
🖐️ raised hand with fingers splayed
🖕 reversed hand with middle finger extended
🖖 raised hand with part between middle and ring fingers vulcan salute
✊ raised fist
✋ raised hand
✌️ victory hand
✍️ writing hand
🫰 hand with index finger and thumb crossed
🫱 rightwards hand
🫲 leftwards hand
🫳 palm down hand
🫴 palm up hand
🫵 index pointing at the viewer
🫶 heart hands
🫷 leftwards pushing hand
🫸 rightwards pushing hand
🙅 face with no good gesture person gesturing
🙅‍♂️ man gesturing no
🙅‍♀️ woman gesturing no
🙆 face with ok gesture person gesturing
🙆‍♂️ man gesturing ok
🙆‍♀️ woman gesturing ok
🙇 person bowing deeply
🙇‍♂️ man bowing
🙇‍♀️ woman bowing
🙈 see-no-evil monkey see no evil
🙉 hear-no-evil monkey hear no evil
🙊 speak-no-evil monkey speak no evil
🙋 happy person raising one hand
🙋‍♂️ man raising hand
🙋‍♀️ woman raising hand
🙌 person raising both hands in celebration
🙍 person frowning
🙍‍♂️ man frowning
🙍‍♀️ woman frowning
🙎 person with pouting face
🙎‍♂️ man pouting
🙎‍♀️ woman pouting
👀 eyes
👁️ eye
👁️‍🗨️ eye in speech bubble
👂 ear
👃 nose
👄 mouth
👅 tongue
👑 crown
👒 womans hat woman’s
👓 eyeglasses glasses
👔 necktie
👕 t-shirt t shirt
👖 jeans
👗 dress
👘 kimono
👙 bikini
👚 womans clothes woman’s
👛 purse
👜 handbag
👝 pouch clutch bag
👞 mans shoe man’s
👟 athletic shoe running
👠 high-heeled shoe high heeled
👡 womans sandal woman’s
👢 womans boots woman’s boot
👣 footprints
👤 bust in silhouette
👥 busts in silhouette
👦 boy
👧 girl
👨 man
👨‍🦲 bald man
👨‍❤️‍👨 couple with heart man man
👨‍🦱 curly haired man
👨‍👦 family man boy
👨‍👦‍👦 family man boy boy
👨‍👧 family man girl
👨‍👧‍👦 family man girl boy
👨‍👧‍👧 family man girl girl
👨‍👨‍👦 family man man boy
👨‍👨‍👦‍👦 family man man boy boy
👨‍👨‍👧 family man man girl
👨‍👨‍👧‍👦 family man man girl boy
👨‍👨‍👧‍👧 family man man girl girl
👨‍👩‍👦 family man woman boy
👨‍👩‍👦‍👦 family man woman boy boy
👨‍👩‍👧 family man woman girl
👨‍👩‍👧‍👦 family man woman girl boy
👨‍👩‍👧‍👧 family man woman girl girl
👨‍❤️‍💋‍👨 kiss man man
👨‍🎨 man artist
👨‍🚀 man astronaut
👨‍🍳 man cook
👨‍🏭 man factory worker
👨‍🌾 man farmer
👨‍🚒 man firefighter
👨‍⚕️ man health worker
👨‍🦽 man in manual wheelchair
👨‍🦼 man in motorized wheelchair
👨‍⚖️ man judge
👨‍🔧 man mechanic
👨‍💼 man office worker
👨‍✈️ man pilot
👨‍🔬 man scientist
👨‍🎤 man singer
👨‍🎓 man student
👨‍🏫 man teacher
👨‍💻 man technologist
👨‍🦯 man with probing cane
👨‍🦰 red haired man
👨‍🦳 white haired man
👨‍🍼 man baby bottle
👩 woman
👩‍🦲 bald woman
👩‍❤️‍👨 couple with heart woman man
👩‍❤️‍👩 couple with heart woman woman
👩‍🦱 curly haired woman
👩‍👦 family woman boy
👩‍👦‍👦 family woman boy boy
👩‍👧 family woman girl
👩‍👧‍👦 family woman girl boy
👩‍👧‍👧 family woman girl girl
👩‍👩‍👦 family woman woman boy
👩‍👩‍👦‍👦 family woman woman boy boy
👩‍👩‍👧 family woman woman girl
👩‍👩‍👧‍👦 family woman woman girl boy
👩‍👩‍👧‍👧 family woman woman girl girl
👩‍❤️‍💋‍👨 kiss woman man
👩‍❤️‍💋‍👩 kiss woman woman
👩‍🦰 red haired woman
👩‍🦳 white haired woman
👩‍🎨 woman artist
👩‍🚀 woman astronaut
👩‍🍳 woman cook
👩‍🏭 woman factory worker
👩‍🌾 woman farmer
👩‍🚒 woman firefighter
👩‍⚕️ woman health worker
👩‍🦽 woman in manual wheelchair
👩‍🦼 woman in motorized wheelchair
👩‍⚖️ woman judge
👩‍🔧 woman mechanic
👩‍💼 woman office worker
👩‍✈️ woman pilot
👩‍🔬 woman scientist
👩‍🎤 woman singer
👩‍🎓 woman student
👩‍🏫 woman teacher
👩‍💻 woman technologist
👩‍🦯 woman with probing cane
👩‍🍼 woman baby bottle
👪 family
👫 man and woman holding hands
👬 two men holding hands
👭 two women holding hands
👮 police officer
👮‍♂️ man police officer
👮‍♀️ woman police officer
👯 woman with bunny ears people
👯‍♂️ men with bunny ears
👯‍♀️ women with bunny ears
👰 bride with veil
👰‍♀️ bride with veil female sign
👰‍♂️ bride with veil male sign
👱 person with blond hair haired
👱‍♂️ blond haired man
👱‍♀️ blond haired woman
👲 man with gua pi mao chinese cap
👳 man with turban person wearing
👳‍♂️ man wearing turban
👳‍♀️ woman wearing turban
👴 older man old
👵 older woman old
👶 baby
👷 construction worker
👷‍♂️ man construction worker
👷‍♀️ woman construction worker
👸 princess
💁 information desk person tipping hand
💁‍♂️ man tipping hand
💁‍♀️ woman tipping hand
💂 guardsman guard
💂‍♂️ man guard
💂‍♀️ woman guard
💃 dancer woman dancing
💄 lipstick
💅 nail polish
💆 face massage person getting
💆‍♂️ man getting massage
💆‍♀️ woman getting massage
💇 haircut person getting
💇‍♂️ man getting haircut
💇‍♀️ woman getting haircut
💈 barber pole
💉 syringe
💊 pill
💋 kiss mark
💌 love letter
💍 ring
💎 gem stone
💏 kiss couplekiss
💐 bouquet
💑 couple with heart
💒 wedding
🧐 face with monocle
🧑 adult
🧑‍🤝‍🧑 people holding hands
🧑‍⚕️ adult staff of aesculapius
🧑‍⚖️ adult scales
🧑‍✈️ adult airplane
🧑‍🌾 adult ear of rice
🧑‍🍳 adult cooking
🧑‍🍼 adult baby bottle
🧑‍🎄 adult christmas tree
🧑‍🎓 adult graduation cap
🧑‍🎤 adult microphone
🧑‍🎨 adult artist palette
🧑‍🏫 adult school
🧑‍🏭 adult factory
🧑‍💻 adult personal computer
🧑‍💼 adult briefcase
🧑‍🔧 adult wrench
🧑‍🔬 adult microscope
🧑‍🚀 adult rocket
🧑‍🚒 adult fire engine
🧑‍🦯 adult probing cane
🧑‍🦰 adult emoji component red hair
🧑‍🦱 adult emoji component curly hair
🧑‍🦲 adult emoji component bald
🧑‍🦳 adult emoji component white hair
🧑‍🦼 adult motorized wheelchair
🧑‍🦽 adult manual wheelchair
🧑‍🧒 adult child
🧑‍🩰 adult ballet shoes
🧒 child
🧓 older adult
🧔 bearded person
🧔‍♀️ bearded person female sign
🧔‍♂️ bearded person male sign
🧕 person with headscarf woman
🧖 person in steamy room
🧖‍♂️ man in steamy room
🧖‍♀️ woman in steamy room
🧗 person climbing
🧗‍♂️ man climbing
🧗‍♀️ woman climbing
🧘 person in lotus position
🧘‍♂️ man in lotus position
🧘‍♀️ woman in lotus position
🧙 mage
🧙‍♂️ man mage
🧙‍♀️ woman mage
🧚 fairy
🧚‍♂️ man fairy
🧚‍♀️ woman fairy
🧛 vampire
🧛‍♂️ man vampire
🧛‍♀️ woman vampire
🧜 merperson
🧜‍♀️ mermaid
🧜‍♂️ merman
🧝 elf
🧝‍♂️ man elf
🧝‍♀️ woman elf
🧞 genie
🧞‍♂️ man genie
🧞‍♀️ woman genie
🧟 zombie
🧟‍♂️ man zombie
🧟‍♀️ woman zombie
🤰 pregnant woman
🤱 breast-feeding breast feeding
🤲 palms up together
🤳 selfie
🤴 prince
🤵 man in tuxedo
🤵‍♀️ man in tuxedo female sign
🤵‍♂️ man in tuxedo male sign
🤶 mother christmas mrs. claus
🤷 shrug person shrugging
🤷‍♂️ man shrugging
🤷‍♀️ woman shrugging
🤸 person doing cartwheel cartwheeling
🤸‍♂️ man cartwheeling
🤸‍♀️ woman cartwheeling
🤹 juggling person
🤹‍♂️ man juggling
🤹‍♀️ woman juggling
🤺 fencer person fencing
🤼 wrestlers people wrestling
🤼‍♂️ men wrestling
🤼‍♀️ women wrestling
🤽 water polo person playing
🤽‍♂️ man playing water polo
🤽‍♀️ woman playing water polo
🤾 handball person playing
🤾‍♂️ man playing handball
🤾‍♀️ woman playing handball
🐀 rat
🐁 mouse mouse2
🐂 ox
🐃 water buffalo
🐄 cow cow2
🐅 tiger tiger2
🐆 leopard
🐇 rabbit rabbit2
🐈 cat cat2
🐈‍⬛ cat black large square
🐉 dragon
🐊 crocodile
🐋 whale whale2
🐌 snail
🐍 snake
🐎 horse racehorse
🐏 ram
🐐 goat
🐑 sheep ewe
🐒 monkey
🐓 rooster
🐔 chicken
🐕 dog dog2
🐕‍🦺 service dog
🐖 pig pig2
🐗 boar
🐘 elephant
🐙 octopus
🐚 spiral shell
🐛 bug
🐜 ant
🐝 honeybee
🐞 lady beetle
🐟 fish
🐠 tropical fish
🐡 blowfish
🐢 turtle
🐣 hatching chick
🐤 baby chick
🐥 front-facing baby chick front facing
🐦 bird
🐦‍⬛ bird black large square
🐦‍🔥 bird fire
🐧 penguin
🐨 koala
🐩 poodle
🐪 dromedary camel
🐫 bactrian camel
🐬 dolphin
🐭 mouse face
🐮 cow face
🐯 tiger face
🐰 rabbit face
🐱 cat face
🐲 dragon face
🐳 spouting whale
🐴 horse face
🐵 monkey face
🐶 dog face
🐷 pig face
🐸 frog face
🐹 hamster face
🐺 wolf face
🐻 bear face
🐻‍❄️ bear face snowflake
🐼 panda face
🐽 pig nose
🐾 paw prints
🐿️ chipmunk
🦀 crab
🦁 lion face
🦂 scorpion
🦃 turkey
🦄 unicorn face
🦅 eagle
🦆 duck
🦇 bat
🦈 shark
🦉 owl
🦊 fox face
🦋 butterfly
🦌 deer
🦍 gorilla
🦎 lizard
🦏 rhinoceros
🦐 shrimp
🦑 squid
🦒 giraffe face
🦓 zebra face
🦔 hedgehog
🦕 sauropod
🦖 t-rex t rex
🦗 cricket
🦘 kangaroo
🦙 llama
🦚 peacock
🦛 hippopotamus
🦜 parrot
🦝 raccoon
🦞 lobster
🦟 mosquito
🦠 microbe
🦡 badger
🦢 swan
🦣 mammoth
🦤 dodo
🦥 sloth
🦦 otter
🦧 orangutan
🦨 skunk
🦩 flamingo
🦪 oyster
🦫 beaver
🦬 bison
🦭 seal
🦮 guide dog
🌰 chestnut
🌱 seedling
🌲 evergreen tree
🌳 deciduous tree
🌴 palm tree
🌵 cactus
🌶️ hot pepper
🌷 tulip
🌸 cherry blossom
🌹 rose
🌺 hibiscus
🌻 sunflower
🌼 blossom
🌽 ear of maize corn
🌾 ear of rice sheaf
🌿 herb
🍀 four leaf clover
🍁 maple leaf
🍂 fallen leaf
🍃 leaf fluttering in wind
🍄 mushroom
🍄‍🟫 mushroom large brown square
🍅 tomato
🍆 aubergine eggplant
🍇 grapes
🍈 melon
🍉 watermelon
🍊 tangerine
🍋 lemon
🍋‍🟩 lemon large green square
🍌 banana
🍍 pineapple
🍎 red apple
🍏 green apple
🍐 pear
🍑 peach
🍒 cherries
🍓 strawberry
🍔 hamburger
🍕 slice of pizza
🍖 meat on bone
🍗 poultry leg
🍘 rice cracker
🍙 rice ball
🍚 cooked rice
🍛 curry and rice
🍜 steaming bowl
🍝 spaghetti
🍞 bread
🍟 french fries
🍠 roasted sweet potato
🍡 dango
🍢 oden
🍣 sushi
🍤 fried shrimp
🍥 fish cake with swirl design
🍦 soft ice cream
🍧 shaved ice
🍨 ice cream
🍩 doughnut
🍪 cookie
🍫 chocolate bar
🍬 candy
🍭 lollipop
🍮 custard
🍯 honey pot
🍰 shortcake
🍱 bento box
🍲 pot of food
🍳 cooking
🍴 fork and knife
🍵 teacup without handle
🍶 sake bottle and cup
🍷 wine glass
🍸 cocktail glass
🍹 tropical drink
🍺 beer mug
🍻 clinking beer mugs
🍼 baby bottle
🍽️ fork and knife with plate
🍾 bottle with popping cork
🍿 popcorn
🥐 croissant
🥑 avocado
🥒 cucumber
🥓 bacon
🥔 potato
🥕 carrot
🥖 baguette bread
🥗 green salad
🥘 shallow pan of food
🥙 stuffed flatbread
🥚 egg
🥛 glass of milk
🥜 peanuts
🥝 kiwifruit kiwi fruit
🥞 pancakes
🥟 dumpling
🥠 fortune cookie
🥡 takeout box
🥢 chopsticks
🥣 bowl with spoon
🥤 cup with straw
🥥 coconut
🥦 broccoli
🥧 pie
🥨 pretzel
🥩 cut of meat
🥪 sandwich
🥫 canned food
🥬 leafy green
🥭 mango
🥮 moon cake
🥯 bagel
©️ copyright sign
®️ registered sign
‼️ double exclamation mark
⁉️ exclamation question mark
™️ trade mark sign
ℹ️ information source
↔️ left right arrow
↕️ up down arrow
↖️ north west arrow up left
↗️ north east arrow up right
↘️ south east arrow down right
↙️ south west arrow down left
↩️ leftwards arrow with hook right curving left
↪️ rightwards arrow with hook left curving right
⌚ watch
⌛ hourglass done
⌨️ keyboard
⏏️ eject symbol button
⏩ black right-pointing double triangle fast forward button
⏪ black left-pointing double triangle fast reverse button
⏫ black up-pointing double triangle fast up button
⏬ black down-pointing double triangle fast down button
⏭️ black right-pointing double triangle with vertical bar next track button
⏮️ black left-pointing double triangle with vertical bar last track button
⏯️ black right-pointing triangle with double vertical bar play or pause button
⏰ alarm clock
⏱️ stopwatch
⏲️ timer clock
⏳ hourglass with flowing sand not done
⏸️ double vertical bar pause button
⏹️ black square for stop button
⏺️ black circle for record button
Ⓜ️ circled latin capital letter m
▪️ black small square
▫️ white small square
▶️ black right-pointing triangle play button
◀️ black left-pointing triangle reverse button
◻️ white medium square
◼️ black medium square
◽ white medium small square
◾ black medium small square
☀️ black sun with rays
☁️ cloud
☂️ umbrella
☃️ snowman
☄️ comet
☎️ black telephone
☑️ ballot box with check
☔ umbrella with rain drops
☕ hot beverage
☘️ shamrock
☝️ white up pointing index
☠️ skull and crossbones
☢️ radioactive sign
☣️ biohazard sign
☦️ orthodox cross
☪️ star and crescent
☮️ peace symbol
☯️ yin yang
☸️ wheel of dharma
♀️ female sign
♂️ male sign
♈ aries
♉ taurus
♊ gemini
♋ cancer
♌ leo
♍ virgo
♎ libra
♏ scorpius scorpio
♐ sagittarius
♑ capricorn
♒ aquarius
♓ pisces
♟️ black chess pawn
♠️ black spade suit
♣️ black club suit
♥️ black heart suit
♦️ black diamond suit
♨️ hot springs
♻️ black universal recycling symbol
♾️ permanent paper sign infinity
♿ wheelchair symbol
⚒️ hammer and pick
⚓ anchor
⚔️ crossed swords
⚕️ staff of aesculapius medical symbol
⚖️ scales balance scale
⚗️ alembic
⚙️ gear
⚛️ atom symbol
⚜️ fleur-de-lis fleur de lis
⚠️ warning sign
⚡ high voltage sign
⚧️ male with stroke and male and female sign
⚪ medium white circle
⚫ medium black circle
⚰️ coffin
⚱️ funeral urn
⚽ soccer ball
⚾ baseball
⛄ snowman without snow
⛅ sun behind cloud
⛈️ thunder cloud and rain with lightning
⛎ ophiuchus
⛏️ pick
⛑️ helmet with white cross rescue worker’s
⛓️ chains
⛓️‍💥 chains collision symbol
⛔ no entry
⛩️ shinto shrine
⛪ church
⛰️ mountain
⛱️ umbrella on ground
⛲ fountain
⛴️ ferry
⛵ sailboat
⛷️ skier
⛸️ ice skate
⛹️ person with ball bouncing
⛹️‍♂️ man bouncing ball
⛹️‍♀️ woman bouncing ball
⛺ tent
⛽ fuel pump
✂️ black scissors
✅ white heavy check mark
✈️ airplane
✉️ envelope
✏️ pencil pencil2
✒️ black nib
✔️ heavy check mark
✖️ heavy multiplication x
✝️ latin cross
✡️ star of david
✨ sparkles
✳️ eight spoked asterisk
✴️ eight pointed black star
❄️ snowflake
❇️ sparkle
❌ cross mark
❎ negative squared cross mark button
❓ black question mark ornament
❔ white question mark ornament
❕ white exclamation mark ornament
❗ heavy exclamation mark symbol
➕ heavy plus sign
➖ heavy minus sign
➗ heavy division sign
➡️ black rightwards arrow right
➰ curly loop
➿ double curly loop
⤴️ arrow pointing rightwards then curving upwards right up
⤵️ arrow pointing rightwards then curving downwards right down
⬅️ leftwards black arrow left
⬆️ upwards black arrow up
⬇️ downwards black arrow down
⬛ black large square
⬜ white large square
⭐ white medium star
⭕ heavy large circle
〰️ wavy dash
〽️ part alternation mark
㊗️ circled ideograph congratulation japanese congratulations button
㊙️ circled ideograph secret japanese button
🀄 mahjong tile red dragon
🃏 playing card black joker
🅰️ negative squared latin capital letter a button (blood type)
🅱️ negative squared latin capital letter b button (blood type)
🅾️ negative squared latin capital letter o button (blood type)
🅿️ negative squared latin capital letter p button
🆎 negative squared ab button (blood type)
🆑 squared cl button
🆒 squared cool button
🆓 squared free button
🆔 squared id button
🆕 squared new button
🆖 squared ng button
🆗 squared ok button
🆘 squared sos button
🆙 squared up with exclamation mark up! button
🆚 squared vs button
🈁 squared katakana koko japanese here button
🈂️ squared katakana sa japanese service charge button
🈚 squared cjk unified ideograph-7121 japanese free of charge button
🈯 squared cjk unified ideograph-6307 japanese reserved button
🈲 squared cjk unified ideograph-7981 japanese prohibited button
🈳 squared cjk unified ideograph-7a7a japanese vacancy button
🈴 squared cjk unified ideograph-5408 japanese passing grade button
🈵 squared cjk unified ideograph-6e80 japanese no vacancy button
🈶 squared cjk unified ideograph-6709 japanese not free of charge button
🈷️ squared cjk unified ideograph-6708 japanese monthly amount button
🈸 squared cjk unified ideograph-7533 japanese application button
🈹 squared cjk unified ideograph-5272 japanese discount button
🈺 squared cjk unified ideograph-55b6 japanese open for business button
🉐 circled ideograph advantage japanese bargain button
🉑 circled ideograph accept japanese acceptable button
🌀 cyclone
🌁 foggy
🌂 closed umbrella
🌃 night with stars
🌄 sunrise over mountains
🌅 sunrise
🌆 cityscape at dusk
🌇 sunset over buildings
🌈 rainbow
🌉 bridge at night
🌊 water wave
🌋 volcano
🌌 milky way
🌍 earth globe europe-africa showing europe africa
🌎 earth globe americas showing
🌏 earth globe asia-australia showing asia australia
🌐 globe with meridians
🌑 new moon symbol
🌒 waxing crescent moon symbol
🌓 first quarter moon symbol
🌔 waxing gibbous moon symbol
🌕 full moon symbol
🌖 waning gibbous moon symbol
🌗 last quarter moon symbol
🌘 waning crescent moon symbol
🌙 crescent moon
🌚 new moon with face
🌛 first quarter moon with face
🌜 last quarter moon with face
🌝 full moon with face
🌞 sun with face
🌟 glowing star
🌠 shooting star
🌡️ thermometer
🌤️ white sun with small cloud behind
🌥️ white sun behind cloud large
🌦️ white sun behind cloud with rain
🌧️ cloud with rain
🌨️ cloud with snow
🌩️ cloud with lightning
🌪️ cloud with tornado
🌫️ fog
🌬️ wind blowing face
🌭 hot dog
🌮 taco
🌯 burrito
🎀 ribbon
🎁 wrapped present gift
🎂 birthday cake
🎃 jack-o-lantern jack o lantern
🎄 christmas tree
🎅 father christmas santa claus
🎆 fireworks
🎇 firework sparkler
🎈 balloon
🎊 confetti ball
🎋 tanabata tree
🎌 crossed flags
🎍 pine decoration
🎎 japanese dolls
🎏 carp streamer
🎐 wind chime
🎑 moon viewing ceremony
🎒 school satchel backpack
🎓 graduation cap
🎖️ military medal
🎗️ reminder ribbon
🎙️ studio microphone
🎚️ level slider
🎛️ control knobs
🎞️ film frames
🎟️ admission tickets
🎠 carousel horse
🎡 ferris wheel
🎢 roller coaster
🎣 fishing pole and fish
🎤 microphone
🎥 movie camera
🎦 cinema
🎧 headphone
🎨 artist palette
🎩 top hat
🎪 circus tent
🎫 ticket
🎬 clapper board
🎭 performing arts
🎮 video game
🎯 direct hit
🎰 slot machine
🎱 billiards pool 8 ball
🎲 game die
🎳 bowling
🎴 flower playing cards
🎵 musical note
🎶 multiple musical notes
🎷 saxophone
🎸 guitar
🎹 musical keyboard
🎺 trumpet
🎻 violin
🎼 musical score
🎽 running shirt with sash
🎾 tennis racquet and ball
🎿 ski and ski boot skis
🏀 basketball and hoop
🏁 chequered flag
🏂 snowboarder
🏃 runner person running
🏃‍♂️ man running
🏃‍♀️ woman running
🏃‍➡️ runner black rightwards arrow
🏄 surfer person surfing
🏄‍♂️ man surfing
🏄‍♀️ woman surfing
🏅 sports medal
🏆 trophy
🏇 horse racing
🏈 american football
🏉 rugby football
🏊 swimmer person swimming
🏊‍♂️ man swimming
🏊‍♀️ woman swimming
🏋️ weight lifter person lifting weights
🏋️‍♂️ man lifting weights
🏋️‍♀️ woman lifting weights
🏌️ golfer person golfing
🏌️‍♂️ man golfing
🏌️‍♀️ woman golfing
🏍️ racing motorcycle
🏎️ racing car
🏏 cricket bat and ball game
🏐 volleyball
🏑 field hockey stick and ball
🏒 ice hockey stick and puck
🏓 table tennis paddle and ball ping pong
🏔️ snow capped mountain
🏕️ camping
🏖️ beach with umbrella
🏗️ building construction
🏘️ house buildings houses
🏙️ cityscape
🏚️ derelict house building
🏛️ classical building
🏜️ desert
🏝️ desert island
🏞️ national park
🏟️ stadium
🏠 house building
🏡 house with garden
🏢 office building
🏣 japanese post office
🏤 european post office
🏥 hospital
🏦 bank
🏧 automated teller machine atm sign
🏨 hotel
🏩 love hotel
🏪 convenience store
🏫 school
🏬 department store
🏭 factory
🏮 izakaya lantern red paper
🏯 japanese castle
🏰 european castle
🏳️ waving white flag
🏳️‍🌈 rainbow flag
🏳️‍⚧️ waving white flag male with stroke and male and female sign
🏴 waving black flag
🏴‍☠️ pirate flag
🏵️ rosette
🏷️ label
🏸 badminton racquet and shuttlecock
🏹 bow and arrow
🏺 amphora
💠 diamond shape with a dot inside
💡 electric light bulb
💢 anger symbol
💣 bomb
💤 sleeping symbol zzz
💥 collision symbol
💦 splashing sweat symbol droplets
💧 droplet
💨 dash symbol dashing away
💩 pile of poo
💪 flexed biceps
💫 dizzy symbol
💬 speech balloon
💭 thought balloon
💮 white flower
💯 hundred points symbol
💰 money bag
💱 currency exchange
💲 heavy dollar sign
💳 credit card
💴 banknote with yen sign
💵 banknote with dollar sign
💶 banknote with euro sign
💷 banknote with pound sign
💸 money with wings
💹 chart with upwards trend and yen sign increasing
💺 seat
💻 personal computer laptop
💼 briefcase
💽 minidisc computer disk
💾 floppy disk
💿 optical disc disk
📀 dvd
📁 file folder
📂 open file folder
📃 page with curl
📄 page facing up
📅 calendar date
📆 tear-off calendar
📇 card index
📈 chart with upwards trend increasing
📉 chart with downwards trend decreasing
📊 bar chart
📋 clipboard
📌 pushpin
📍 round pushpin
📎 paperclip
📏 straight ruler
📐 triangular ruler
📑 bookmark tabs
📒 ledger
📓 notebook
📔 notebook with decorative cover
📕 closed book
📖 open book
📗 green book
📘 blue book
📙 orange book
📚 books
📛 name badge
📜 scroll
📝 memo
📞 telephone receiver
📟 pager
📠 fax machine
📡 satellite antenna
📢 public address loudspeaker
📣 cheering megaphone
📤 outbox tray
📥 inbox tray
📦 package
📧 e-mail symbol e mail
📨 incoming envelope
📩 envelope with downwards arrow above
📪 closed mailbox with lowered flag
📫 closed mailbox with raised flag
📬 open mailbox with raised flag
📭 open mailbox with lowered flag
📮 postbox
📯 postal horn
📰 newspaper
📱 mobile phone
📲 mobile phone with rightwards arrow at left
📳 vibration mode
📴 mobile phone off
📵 no mobile phones
📶 antenna with bars
📷 camera
📸 camera with flash
📹 video camera
📺 television
📻 radio
📼 videocassette
📽️ film projector
📿 prayer beads
🔀 twisted rightwards arrows shuffle tracks button
🔁 clockwise rightwards and leftwards open circle arrows repeat button
🔂 clockwise rightwards and leftwards open circle arrows with circled one overlay repeat single button
🔃 clockwise downwards and upwards open circle arrows vertical
🔄 anticlockwise downwards and upwards open circle arrows counterclockwise button
🔅 low brightness symbol dim button
🔆 high brightness symbol bright button
🔇 speaker with cancellation stroke muted
🔈 speaker low volume
🔉 speaker with one sound wave medium volume
🔊 speaker with three sound waves high volume
🔋 battery
🔌 electric plug
🔍 left-pointing magnifying glass tilted left
🔎 right-pointing magnifying glass tilted right
🔏 lock with ink pen locked
🔐 closed lock with key locked
🔑 key
🔒 lock locked
🔓 open lock unlocked
🔔 bell
🔕 bell with cancellation stroke slash
🔖 bookmark
🔗 link symbol
🔘 radio button
🔙 back with leftwards arrow above
🔚 end with leftwards arrow above
🔛 on with exclamation mark with left right arrow above on!
🔜 soon with rightwards arrow above
🔝 top with upwards arrow above
🔞 no one under eighteen symbol
🔟 keycap ten 10
🔠 input symbol for latin capital letters uppercase
🔡 input symbol for latin small letters lowercase
🔢 input symbol for numbers
🔣 input symbol for symbols
🔤 input symbol for latin letters
🔦 electric torch flashlight
🔧 wrench
🔨 hammer
🔩 nut and bolt
🔪 hocho kitchen knife
🔫 pistol
🔬 microscope
🔭 telescope
🔮 crystal ball
🔯 six pointed star with middle dot dotted
🔰 japanese symbol for beginner
🔱 trident emblem
🔲 black square button
🔳 white square button
🔴 large red circle
🔵 large blue circle
🔶 large orange diamond
🔷 large blue diamond
🔸 small orange diamond
🔹 small blue diamond
🔺 up-pointing red triangle pointed up
🔻 down-pointing red triangle pointed down
🔼 up-pointing small red triangle upwards button
🔽 down-pointing small red triangle downwards button
🕉️ om symbol
🕊️ dove of peace
🕋 kaaba
🕌 mosque
🕍 synagogue
🕎 menorah with nine branches
🕐 clock face one oclock o’clock
🕑 clock face two oclock o’clock
🕒 clock face three oclock o’clock
🕓 clock face four oclock o’clock
🕔 clock face five oclock o’clock
🕕 clock face six oclock o’clock
🕖 clock face seven oclock o’clock
🕗 clock face eight oclock o’clock
🕘 clock face nine oclock o’clock
🕙 clock face ten oclock o’clock
🕚 clock face eleven oclock o’clock
🕛 clock face twelve oclock o’clock
🕜 clock face one-thirty one thirty
🕝 clock face two-thirty two thirty
🕞 clock face three-thirty three thirty
🕟 clock face four-thirty four thirty
🕠 clock face five-thirty five thirty
🕡 clock face six-thirty six thirty
🕢 clock face seven-thirty seven thirty
🕣 clock face eight-thirty eight thirty
🕤 clock face nine-thirty nine thirty
🕥 clock face ten-thirty ten thirty
🕦 clock face eleven-thirty eleven thirty
🕧 clock face twelve-thirty twelve thirty
🕯️ candle
🕰️ mantelpiece clock
🕳️ hole
🕴️ man in business suit levitating
🕵️ sleuth or spy detective
🕵️‍♂️ man detective
🕵️‍♀️ woman detective
🕶️ dark sunglasses
🕷️ spider
🕸️ spider web
🕹️ joystick
🕺 man dancing
🖇️ linked paperclips
🖊️ lower left ballpoint pen
🖋️ lower left fountain pen
🖌️ lower left paintbrush
🖍️ lower left crayon
🖥️ desktop computer
🖨️ printer
🖱️ three button mouse computer
🖲️ trackball
🖼️ frame with picture framed
🗂️ card index dividers
🗃️ card file box
🗄️ file cabinet
🗑️ wastebasket
🗒️ spiral note pad notepad
🗓️ spiral calendar pad
🗜️ compression clamp
🗝️ old key
🗞️ rolled-up newspaper rolled up
🗡️ dagger knife
🗣️ speaking head in silhouette
🗨️ left speech bubble
🗯️ right anger bubble
🗳️ ballot box with ballot
🗺️ world map
🗻 mount fuji
🗼 tokyo tower
🗽 statue of liberty
🗾 silhouette of japan
🗿 moyai moai
🚀 rocket
🚁 helicopter
🚂 steam locomotive
🚃 railway car
🚄 high-speed train high speed
🚅 high-speed train with bullet nose
🚆 train train2
🚇 metro
🚈 light rail
🚉 station
🚊 tram
🚋 tram car train
🚌 bus
🚍 oncoming bus
🚎 trolleybus
🚏 bus stop
🚐 minibus
🚑 ambulance
🚒 fire engine
🚓 police car
🚔 oncoming police car
🚕 taxi
🚖 oncoming taxi
🚗 automobile
🚘 oncoming automobile
🚙 recreational vehicle sport utility
🚚 delivery truck
🚛 articulated lorry
🚜 tractor
🚝 monorail
🚞 mountain railway
🚟 suspension railway
🚠 mountain cableway
🚡 aerial tramway
🚢 ship
🚣 rowboat person rowing boat
🚣‍♂️ man rowing boat
🚣‍♀️ woman rowing boat
🚤 speedboat
🚥 horizontal traffic light
🚦 vertical traffic light
🚧 construction sign
🚨 police cars revolving light car
🚩 triangular flag on post
🚪 door
🚫 no entry sign prohibited
🚬 smoking symbol cigarette
🚭 no smoking symbol
🚮 put litter in its place symbol bin sign
🚯 do not litter symbol no littering
🚰 potable water symbol
🚱 non-potable water symbol non potable
🚲 bicycle
🚳 no bicycles
🚴 bicyclist person biking
🚴‍♂️ man biking
🚴‍♀️ woman biking
🚵 mountain bicyclist person biking
🚵‍♂️ man mountain biking
🚵‍♀️ woman mountain biking
🚶 pedestrian person walking
🚶‍♂️ man walking
🚶‍♀️ woman walking
🚶‍➡️ pedestrian black rightwards arrow
🚷 no pedestrians
🚸 children crossing
🚹 mens symbol men’s room
🚺 womens symbol women’s room
🚻 restroom
🚼 baby symbol
🚽 toilet
🚾 water closet
🚿 shower
🛀 bath person taking
🛁 bathtub
🛂 passport control
🛃 customs
🛄 baggage claim
🛅 left luggage
🛋️ couch and lamp
🛌 sleeping accommodation person in bed
🛍️ shopping bags
🛎️ bellhop bell
🛏️ bed
🛐 place of worship
🛑 octagonal sign stop
🛒 shopping trolley cart
🛕 hindu temple
🛖 hut
🛗 elevator
🛜 wireless
🛝 playground slide
🛞 wheel
🛟 ring buoy
🛠️ hammer and wrench
🛡️ shield
🛢️ oil drum
🛣️ motorway
🛤️ railway track
🛥️ motor boat
🛩️ small airplane
🛫 airplane departure
🛬 airplane arriving arrival
🛰️ satellite
🛳️ passenger ship
🛴 scooter kick
🛵 motor scooter
🛶 canoe
🛷 sled
🛸 flying saucer
🛹 skateboard
🛺 auto rickshaw
🛻 pickup truck
🛼 roller skate
🟠 large orange circle
🟡 large yellow circle
🟢 large green circle
🟣 large purple circle
🟤 large brown circle
🟥 large red square
🟦 large blue square
🟧 large orange square
🟨 large yellow square
🟩 large green square
🟪 large purple square
🟫 large brown square
🟰 heavy equals sign
🤌 pinched fingers
🤿 diving mask
🥀 wilted flower
🥁 drum with drumsticks
🥂 clinking glasses
🥃 tumbler glass
🥄 spoon
🥅 goal net
🥇 first place medal 1st
🥈 second place medal 2nd
🥉 third place medal 3rd
🥊 boxing glove
🥋 martial arts uniform
🥌 curling stone
🥍 lacrosse stick and ball
🥎 softball
🥏 flying disc
🥻 sari
🥼 lab coat
🥽 goggles
🥾 hiking boot
🥿 flat shoe
🦯 probing cane
🦰 emoji component red hair
🦱 emoji component curly hair
🦲 emoji component bald
🦳 emoji component white hair
🦴 bone
🦵 leg
🦶 foot
🦷 tooth
🦸 superhero
🦸‍♀️ superhero female sign
🦸‍♂️ superhero male sign
🦹 supervillain
🦹‍♀️ supervillain female sign
🦹‍♂️ supervillain male sign
🦺 safety vest
🦻 ear with hearing aid
🦼 motorized wheelchair
🦽 manual wheelchair
🦾 mechanical arm
🦿 mechanical leg
🧀 cheese wedge
🧁 cupcake
🧂 salt shaker
🧃 beverage box
🧄 garlic
🧅 onion
🧆 falafel
🧇 waffle
🧈 butter
🧉 mate drink
🧊 ice cube
🧋 bubble tea
🧌 troll
🧍 standing person
🧍‍♀️ standing person female sign
🧍‍♂️ standing person male sign
🧎 kneeling person
🧎‍♀️ kneeling person female sign
🧎‍♂️ kneeling person male sign
🧎‍➡️ kneeling person black rightwards arrow
🧏 deaf person
🧏‍♀️ deaf person female sign
🧏‍♂️ deaf person male sign
🧠 brain
🧢 billed cap
🧣 scarf
🧤 gloves
🧥 coat
🧦 socks
🧧 red gift envelope
🧨 firecracker
🧩 jigsaw puzzle piece
🧪 test tube
🧫 petri dish
🧬 dna double helix
🧭 compass
🧮 abacus
🧯 fire extinguisher
🧰 toolbox
🧱 brick
🧲 magnet
🧳 luggage
🧴 lotion bottle
🧵 spool of thread
🧶 ball of yarn
🧷 safety pin
🧸 teddy bear
🧹 broom
🧺 basket
🧻 roll of paper
🧼 bar of soap
🧽 sponge
🧾 receipt
🧿 nazar amulet
🩰 ballet shoes
🩱 one-piece swimsuit one piece
🩲 briefs
🩳 shorts
🩴 thong sandal
🩸 drop of blood
🩹 adhesive bandage
🩺 stethoscope
🩻 x-ray
🩼 crutch
🪀 yo-yo yo yo
🪁 kite
🪂 parachute
🪃 boomerang
🪄 magic wand
🪅 pinata
🪆 nesting dolls
🪇 maracas
🪈 flute
🪉 harp
🪏 shovel
🪐 ringed planet
🪑 chair
🪒 razor
🪓 axe
🪔 diya lamp
🪕 banjo
🪖 military helmet
🪗 accordion
🪘 long drum
🪙 coin
🪚 carpentry saw
🪛 screwdriver
🪜 ladder
🪝 hook
🪞 mirror
🪟 window
🪠 plunger
🪡 sewing needle
🪢 knot
🪣 bucket
🪤 mouse trap
🪥 toothbrush
🪦 headstone
🪧 placard
🪨 rock
🪩 mirror ball
🪪 identification card
🪫 low battery
🪬 hamsa
🪭 folding hand fan
🪮 hair pick
🪯 khanda
🪰 fly
🪱 worm
🪲 beetle
🪳 cockroach
🪴 potted plant
🪵 wood
🪶 feather
🪷 lotus
🪸 coral
🪹 empty nest
🪺 nest with eggs
🪻 hyacinth
🪼 jellyfish
🪽 wing
🪾 leafless tree
🪿 goose
🫀 anatomical heart
🫁 lungs
🫂 people hugging
🫃 pregnant man
🫄 pregnant person
🫅 person with crown
🫆 fingerprint
🫎 moose
🫏 donkey
🫐 blueberries
🫑 bell pepper
🫒 olive
🫓 flatbread
🫔 tamale
🫕 fondue
🫖 teapot
🫗 pouring liquid
🫘 beans
🫙 jar
🫚 ginger root
🫛 pea pod
🫜 root vegetable
🫟 splatter
#️⃣ keycap #
*️⃣ keycap *
0️⃣ keycap 0
1️⃣ keycap 1
2️⃣ keycap 2
3️⃣ keycap 3
4️⃣ keycap 4
5️⃣ keycap 5
6️⃣ keycap 6
7️⃣ keycap 7
8️⃣ keycap 8
9️⃣ keycap 9
🇦🇫 flag Afghanistan afghanistan
🇦🇱 flag Albania albania
🇩🇿 flag Algeria algeria
🇦🇸 flag American Samoa american samoa
🇦🇩 flag Andorra andorra
🇦🇴 flag Angola angola
🇦🇮 flag Anguilla anguilla
🇦🇶 flag Antarctica antarctica
🇦🇬 flag Antigua & Barbuda antigua barbuda
🇦🇷 flag Argentina argentina
🇦🇲 flag Armenia armenia
🇦🇼 flag Aruba aruba
🇦🇨 flag Ascension Island ascension island
🇦🇺 flag Australia australia
🇦🇹 flag Austria austria
🇦🇿 flag Azerbaijan azerbaijan
🇧🇸 flag Bahamas bahamas
🇧🇭 flag Bahrain bahrain
🇧🇩 flag Bangladesh bangladesh
🇧🇧 flag Barbados barbados
🇧🇾 flag Belarus belarus
🇧🇪 flag Belgium belgium
🇧🇿 flag Belize belize
🇧🇯 flag Benin benin
🇧🇲 flag Bermuda bermuda
🇧🇹 flag Bhutan bhutan
🇧🇴 flag Bolivia bolivia
🇧🇦 flag Bosnia & Herzegovina bosnia herzegovina
🇧🇼 flag Botswana botswana
🇧🇻 flag Bouvet Island bouvet island
🇧🇷 flag Brazil brazil
🇮🇴 flag British Indian Ocean Territory british indian ocean territory
🇻🇬 flag British Virgin Islands british virgin islands
🇧🇳 flag Brunei brunei
🇧🇬 flag Bulgaria bulgaria
🇧🇫 flag Burkina Faso burkina faso
🇧🇮 flag Burundi burundi
🇰🇭 flag Cambodia cambodia
🇨🇲 flag Cameroon cameroon
🇨🇦 flag Canada canada
🇮🇨 flag Canary Islands canary islands
🇨🇻 flag Cape Verde cape verde
🇧🇶 flag Caribbean Netherlands caribbean netherlands
🇰🇾 flag Cayman Islands cayman islands
🇨🇫 flag Central African Republic central african republic
🇪🇦 flag Ceuta & Melilla ceuta melilla
🇹🇩 flag Chad chad
🇨🇱 flag Chile chile
🇨🇳 flag China china
🇨🇽 flag Christmas Island christmas island
🇨🇵 flag Clipperton Island clipperton island
🇨🇨 flag Cocos (Keeling) Islands cocos (keeling) islands
🇨🇴 flag Colombia colombia
🇰🇲 flag Comoros comoros
🇨🇬 flag Congo - Brazzaville congo brazzaville
🇨🇩 flag Congo - Kinshasa congo kinshasa
🇨🇰 flag Cook Islands cook islands
🇨🇷 flag Costa Rica costa rica
🇭🇷 flag Croatia croatia
🇨🇺 flag Cuba cuba
🇨🇼 flag Curaçao curaçao
🇨🇾 flag Cyprus cyprus
🇨🇿 flag Czechia czechia
🇨🇮 flag Côte d’Ivoire côte d’ivoire
🇩🇰 flag Denmark denmark
🇩🇬 flag Diego Garcia diego garcia
🇩🇯 flag Djibouti djibouti
🇩🇲 flag Dominica dominica
🇩🇴 flag Dominican Republic dominican republic
🇪🇨 flag Ecuador ecuador
🇪🇬 flag Egypt egypt
🇸🇻 flag El Salvador el salvador
🏴󠁧󠁢󠁥󠁮󠁧󠁿 flag England england
🇬🇶 flag Equatorial Guinea equatorial guinea
🇪🇷 flag Eritrea eritrea
🇪🇪 flag Estonia estonia
🇸🇿 flag Eswatini swaziland
🇪🇹 flag Ethiopia ethiopia
🇪🇺 flag European Union european union
🇫🇰 flag Falkland Islands falkland islands
🇫🇴 flag Faroe Islands faroe islands
🇫🇯 flag Fiji fiji
🇫🇮 flag Finland finland
🇫🇷 flag France france
🇬🇫 flag French Guiana french guiana
🇵🇫 flag French Polynesia french polynesia
🇹🇫 flag French Southern Territories french southern territories
🇬🇦 flag Gabon gabon
🇬🇲 flag Gambia gambia
🇬🇪 flag Georgia georgia
🇩🇪 flag Germany germany
🇬🇭 flag Ghana ghana
🇬🇮 flag Gibraltar gibraltar
🇬🇷 flag Greece greece
🇬🇱 flag Greenland greenland
🇬🇩 flag Grenada grenada
🇬🇵 flag Guadeloupe guadeloupe
🇬🇺 flag Guam guam
🇬🇹 flag Guatemala guatemala
🇬🇬 flag Guernsey guernsey
🇬🇳 flag Guinea guinea
🇬🇼 flag Guinea-Bissau guinea bissau
🇬🇾 flag Guyana guyana
🇭🇹 flag Haiti haiti
🇭🇲 flag Heard & McDonald Islands heard mcdonald islands
🇭🇳 flag Honduras honduras
🇭🇰 flag Hong Kong SAR China hong kong sar china
🇭🇺 flag Hungary hungary
🇮🇸 flag Iceland iceland
🇮🇳 flag India india
🇮🇩 flag Indonesia indonesia
🇮🇷 flag Iran iran
🇮🇶 flag Iraq iraq
🇮🇪 flag Ireland ireland
🇮🇲 flag Isle of Man isle man
🇮🇱 flag Israel israel
🇮🇹 flag Italy italy
🇯🇲 flag Jamaica jamaica
🇯🇵 flag Japan for japan
🇯🇪 flag Jersey jersey
🇯🇴 flag Jordan jordan
🇰🇿 flag Kazakhstan kazakhstan
🇰🇪 flag Kenya kenya
🇰🇮 flag Kiribati kiribati
🇽🇰 flag Kosovo kosovo
🇰🇼 flag Kuwait kuwait
🇰🇬 flag Kyrgyzstan kyrgyzstan
🇱🇦 flag Laos laos
🇱🇻 flag Latvia latvia
🇱🇧 flag Lebanon lebanon
🇱🇸 flag Lesotho lesotho
🇱🇷 flag Liberia liberia
🇱🇾 flag Libya libya
🇱🇮 flag Liechtenstein liechtenstein
🇱🇹 flag Lithuania lithuania
🇱🇺 flag Luxembourg luxembourg
🇲🇴 flag Macao SAR China macau sar china
🇲🇬 flag Madagascar madagascar
🇲🇼 flag Malawi malawi
🇲🇾 flag Malaysia malaysia
🇲🇻 flag Maldives maldives
🇲🇱 flag Mali mali
🇲🇹 flag Malta malta
🇲🇭 flag Marshall Islands marshall islands
🇲🇶 flag Martinique martinique
🇲🇷 flag Mauritania mauritania
🇲🇺 flag Mauritius mauritius
🇾🇹 flag Mayotte mayotte
🇲🇽 flag Mexico mexico
🇫🇲 flag Micronesia micronesia
🇲🇩 flag Moldova moldova
🇲🇨 flag Monaco monaco
🇲🇳 flag Mongolia mongolia
🇲🇪 flag Montenegro montenegro
🇲🇸 flag Montserrat montserrat
🇲🇦 flag Morocco morocco
🇲🇿 flag Mozambique mozambique
🇲🇲 flag Myanmar (Burma) myanmar (burma)
🇳🇦 flag Namibia namibia
🇳🇷 flag Nauru nauru
🇳🇵 flag Nepal nepal
🇳🇱 flag Netherlands netherlands
🇳🇨 flag New Caledonia new caledonia
🇳🇿 flag New Zealand new zealand
🇳🇮 flag Nicaragua nicaragua
🇳🇪 flag Niger niger
🇳🇬 flag Nigeria nigeria
🇳🇺 flag Niue niue
🇳🇫 flag Norfolk Island norfolk island
🇰🇵 flag North Korea north korea
🇲🇰 flag North Macedonia macedonia
🇲🇵 flag Northern Mariana Islands northern mariana islands
🇳🇴 flag Norway norway
🇴🇲 flag Oman oman
🇵🇰 flag Pakistan pakistan
🇵🇼 flag Palau palau
🇵🇸 flag Palestinian Territories palestinian territories
🇵🇦 flag Panama panama
🇵🇬 flag Papua New Guinea papua new guinea
🇵🇾 flag Paraguay paraguay
🇵🇪 flag Peru peru
🇵🇭 flag Philippines philippines
🇵🇳 flag Pitcairn Islands pitcairn islands
🇵🇱 flag Poland poland
🇵🇹 flag Portugal portugal
🇵🇷 flag Puerto Rico puerto rico
🇶🇦 flag Qatar qatar
🇷🇴 flag Romania romania
🇷🇺 flag Russia russia
🇷🇼 flag Rwanda rwanda
🇷🇪 flag Réunion réunion
🇼🇸 flag Samoa samoa
🇸🇲 flag San Marino san marino
🇨🇶 flag Sark
🇸🇦 flag Saudi Arabia saudi arabia
🏴󠁧󠁢󠁳󠁣󠁴󠁿 flag Scotland scotland
🇸🇳 flag Senegal senegal
🇷🇸 flag Serbia serbia
🇸🇨 flag Seychelles seychelles
🇸🇱 flag Sierra Leone sierra leone
🇸🇬 flag Singapore singapore
🇸🇽 flag Sint Maarten sint maarten
🇸🇰 flag Slovakia slovakia
🇸🇮 flag Slovenia slovenia
🇸🇧 flag Solomon Islands solomon islands
🇸🇴 flag Somalia somalia
🇿🇦 flag South Africa south africa
🇬🇸 flag South Georgia & South Sandwich Islands south georgia south sandwich islands
🇰🇷 flag South Korea south korea
🇸🇸 flag South Sudan south sudan
🇪🇸 flag Spain spain
🇱🇰 flag Sri Lanka sri lanka
🇧🇱 flag St. Barthélemy st. barthélemy
🇸🇭 flag St. Helena st. helena
🇰🇳 flag St. Kitts & Nevis st. kitts nevis
🇱🇨 flag St. Lucia st. lucia
🇲🇫 flag St. Martin st. martin
🇵🇲 flag St. Pierre & Miquelon st. pierre miquelon
🇻🇨 flag St. Vincent & Grenadines st. vincent grenadines
🇸🇩 flag Sudan sudan
🇸🇷 flag Suriname suriname
🇸🇯 flag Svalbard & Jan Mayen svalbard jan mayen
🇸🇪 flag Sweden sweden
🇨🇭 flag Switzerland switzerland
🇸🇾 flag Syria syria
🇸🇹 flag São Tomé & Príncipe são tomé príncipe
🇹🇼 flag Taiwan taiwan
🇹🇯 flag Tajikistan tajikistan
🇹🇿 flag Tanzania tanzania
🇹🇭 flag Thailand thailand
🇹🇱 flag Timor-Leste timor leste
🇹🇬 flag Togo togo
🇹🇰 flag Tokelau tokelau
🇹🇴 flag Tonga tonga
🇹🇹 flag Trinidad & Tobago trinidad tobago
🇹🇦 flag Tristan da Cunha tristan cunha
🇹🇳 flag Tunisia tunisia
🇹🇲 flag Turkmenistan turkmenistan
🇹🇨 flag Turks & Caicos Islands turks caicos islands
🇹🇻 flag Tuvalu tuvalu
🇹🇷 flag Türkiye for turkey
🇺🇲 flag U.S. Outlying Islands u.s. outlying islands
🇻🇮 flag U.S. Virgin Islands u.s. virgin islands
🇺🇬 flag Uganda uganda
🇺🇦 flag Ukraine ukraine
🇦🇪 flag United Arab Emirates united arab emirates
🇬🇧 flag United Kingdom united kingdom
🇺🇳 flag United Nations united nations
🇺🇸 flag United States united states
🇺🇾 flag Uruguay uruguay
🇺🇿 flag Uzbekistan uzbekistan
🇻🇺 flag Vanuatu vanuatu
🇻🇦 flag Vatican City vatican city
🇻🇪 flag Venezuela venezuela
🇻🇳 flag Vietnam vietnam
🏴󠁧󠁢󠁷󠁬󠁳󠁿 flag Wales wales
🇼🇫 flag Wallis & Futuna wallis futuna
🇪🇭 flag Western Sahara western sahara
🇾🇪 flag Yemen yemen
🇿🇲 flag Zambia zambia
🇿🇼 flag Zimbabwe zimbabwe
⛳ flag in hole
🇦🇽 flag Åland Islands åland islands
""".splitlines()]