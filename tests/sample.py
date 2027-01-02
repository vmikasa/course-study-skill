"""Original synthetic course and a small chart fixture for portable handoff tests."""
import struct
import sys
import zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'course-study/scripts'))
from course import PROFILE, LESSONS, init, read, write
from export import create

def png():
    def block(k,b):
        return struct.pack('>I',len(b))+k+b+struct.pack('>I',zlib.crc32(k+b)&0xffffffff)
    w,h=460,145
    rows=[]
    for y in range(h):
        row=bytearray(b'\x00')
        for x in range(w):
            c=b'\xf5\xf7\xf4'
            if 18<x<442 and y==127: c=b'\x57\x65\x60'
            j=min(4,x//92)
            if 22<=x%92<=68 and 127-[28,75,42,105,60][j]<=y<127:
                c=b'\xe3\x73\x4c' if j==1 else b'\x1d\x76\x67'
            row.extend(c)
        rows.append(row)
    return (b'\x89PNG\r\n\x1a\n'+block(b'IHDR',struct.pack('>IIBBBBB',w,h,8,2,0,0,0))
            +block(b'IDAT',zlib.compress(b''.join(rows)))+block(b'IEND',b''))

def sample(root):
    init(root,'湖畔观测站 · 数据分析基础')
    c=read(root/PROFILE)
    c.update(outline='从气象站的五日记录出发，学习集中趋势、异常值和图表判断。',
             notices=['模拟通知 07　会算中位数并解释选择，能读图比较。'],
             limitations=['虚构课程示例，数字仅用于练习。'])
    write(root/PROFILE,c)
    write(root/'02_课件与教材/图一.png',png())
    items=[]
    def card(i,level,title,method,goal,basis,question,answer,**kwargs):
        items.append(dict(id=f'K{i}',qid=f'Q{i}',title=title,level=level,method=method,goal=goal,basis=basis,
                          question=question,answer=answer,type='模拟练习',evidence=['模拟课堂第 '+str(i)+' 段'],**kwargs))
    card(1,'S','中位数与异常值','计算、理解','能闭卷排序、计算，并用一句话解释为什么选中位数。',
         '本次通知明确要求计算并解释选择。','五次读数为 6、3、4、52、5。用哪个数代表典型水平？',
         '从小到大排列为 3、4、5、6、52，中位数为 5。最大读数 52 拉高了均值，中位数更能代表多数观测。',
         detail='把 52 改成 520 后，中间的读数仍是 5。均值从 14 变成 107.6。')
    card(2,'A','平均数的适用条件','计算、辨析','会求均值，能举出一个不宜单独使用均值的情形。','模拟课堂反复比较两种统计量。',
         '总计 70 个单位，分 5 次观测，均值为多少？','均值为 70 ÷ 5 = 14。异常高值可能让它偏离多数读数。')
    card(3,'C','偶数个读数','理解','说出中间两个值的处理方法。','模拟课堂要求了解。','读数为 2、4、6、8 时中位数是多少？','(4 + 6) ÷ 2 = 5。')
    write(root/LESSONS/'01.json',dict(id='L01',title='五次观测',chapter='第一章　集中趋势',
        content='雨量站代号为白鹭 17。排序得到中间位置，均值则要用全部观测的和除以个数。二者都能表示中心，极端值会显著改变均值。',cards=items))
    items=[]
    card(4,'S','柱形图的高低比较','识图','先确认基线一致，再读出最高柱的位置。','模拟通知要求比较图形。',
         '图一中最高的是从左数第几根柱？','第四根。各柱共用同一基线，可以直接比较高度。',
         images=[dict(path='02_课件与教材/图一.png',caption='图一　五日读数，横向从左到右按日排列。')])
    card(5,'B','读图时的单位','辨析','写出读数前需要核对的信息。','模拟课堂示范了不同量纲的误读。','只有柱高，能否写出具体降雨量？','不能。还要知道纵轴刻度与单位。')
    card(6,'待定','手绘图形','识图','先保留手绘练习。','模拟录音后半句缺失。','本次是否要求手绘？','现有材料不足以定论。',pending='需查完整通知。')
    write(root/LESSONS/'02.json',dict(id='L02',title='一周读图',chapter='第二章　读图',
        content='柱形图用柱长表达数值。比较前先查基线和单位。没有刻度时，只能说明相对高低。',cards=items))
    from evidence import see,reconcile
    see(root,'02_课件与教材/图一.png','第四根最高，未给纵轴刻度。')
    reconcile(root,'K4','仅图','未提供教师音频。','按共同基线比柱高。')
    return create(root,formats='zip,html')

if __name__=='__main__':
    print(sample(Path(sys.argv[1])))
