BPM=80; TAG='測試'; THEME='mint'; THUMB=dict(lines=['a'])
SCENES=[
 dict(kind='rhythm',title='拍手拍腿歌',sub='看下面的圖，一格一拍',say=['看圖一起拍。'],pattern=['拍手','拍手','拍腿','拍腿','舉高','摸肩','踏腳','休息'],loops=6),
 dict(kind='quiz',type='odd',title='哪一個不一樣？',say=['找找看。'],reveal=['在這裡。'],grid=['🍊🍊🍊🍊🍊','🍊🍊🍋🍊🍊','🍊🍊🍊🍊🍊'],target='🍋'),
 dict(kind='quiz',type='count',title='有幾顆蘋果？',say=['找找看。'],reveal=['在這裡。'],grid=['🍎🍌🍎🍇','🍇🍎🍌🍌','🍌🍇🍎🍎'],target='🍎'),
 dict(kind='quiz',type='pattern',title='下一個是什麼？',say=['找找看。'],reveal=['在這裡。'],row=['🍎','🍌','🍎','🍌'],answer_pic='🍎',options=['蘋果','香蕉','葡萄'],correct=0),
 dict(kind='quiz',type='memory',title='誰不見了？',say=['記住。'],say2=['誰不見了？'],reveal=['是傘。'],items=['☂️','👓','🔑','🧢'],missing='☂️',answer='雨傘'),
 dict(kind='quiz',type='choice',title='買菜算一算',say=['多少？'],reveal=['五十。'],pics=['🥬','🥕'],question='高麗菜 30 元 ＋ 紅蘿蔔 20 元',options=['40 元','50 元','60 元'],correct=1)]
