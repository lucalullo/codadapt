"""Private typed state CP90, stdlib only. Not an official persistence format."""
from bisect import bisect_right
from hashlib import sha256
import json,math,struct,zlib
FORMAT="PRIVATE_CODED_CELL_STATE_CP90"
FIELDS=["level","kind","features","coarse_codes","address","contribution","supported"]
def tag(v):
 if v is None:return ("missing",None)
 if type(v) is bool:return ("bool",v)
 if type(v) is str:return ("str",v)
 if type(v) in (int,float) and math.isfinite(v):return ("num",v)
 raise ValueError("Unsupported scalar")
def bits(v):return b"".join(struct.pack("<d",float(x)) for x in v)
def prepare(m):
 if m.get("format")!=FORMAT or m.get("producer")!="2.2.0":raise ValueError("Private format/producer mismatch")
 if m["task"] not in ("binary","multiclass","regression"):raise ValueError("Task")
 if not 1<=len(m["schemas"])<=512 or len(m["columns"])!=len(m["schemas"]):raise ValueError("Schema")
 for s in m["schemas"]:
  if s["kind"]=="categorical":
   s["_vocab"]={tuple(k):v for k,v in s["vocabulary"]};s["_observed"]={tuple(k) for k in s["observed"]}
  elif s["kind"]!="numeric":raise ValueError("Kind")
 return m
def load(path,expected_sha256):
 raw=open(path,"rb").read()
 if len(raw)>4*2**20 or sha256(raw).hexdigest()!=expected_sha256:raise ValueError("Artifact hash/bounds")
 d=zlib.decompressobj();wire=d.decompress(raw,16*2**20+1)
 if not d.eof or d.unused_data or d.unconsumed_tail or len(wire)>16*2**20:raise ValueError("Artifact compressed bounds/trailing")
 return prepare(json.loads(wire))
def encode(m,row):
 if type(row) is not list or len(row)!=len(m["schemas"]):raise ValueError("Width")
 z=[]
 for v,s in zip(row,m["schemas"],strict=True):
  k=tag(v)
  if s["kind"]=="numeric":
   if k[0]=="missing":q=s["missing"]
   elif k[0]=="num":q=bisect_right(s["thresholds"],v)
   else:raise ValueError("Numeric type")
  elif k[0]=="missing":q=s["missing"]
  else:q=s["_vocab"].get(k,s["rare"] if k in s["_observed"] else s["unknown"])
  z.append(q)
 return z
def sigmoid(x):
 if x>=0:return 1/(1+math.exp(-x))
 q=math.exp(x);return q/(1+q)
def calculate(m,row,trace=False):
 z=encode(m,row);coarse=[[a[q] for a,q in zip(maps,z,strict=True)] for maps in m["maps"]];scores=[];heads=[]
 for bank in m["banks"]:
  score=bank["intercept"];reads=[]
  for level,(head,codes) in enumerate(zip(bank["levels"],coarse,strict=False)):
   for f,table in head["single"]:
    addr=codes[f];v=table[addr];score+=v
    if trace:reads.append([level,"unary",[f],[addr],addr,v,True])
   for features,books,table in head["interaction"]:
    inputs=[codes[f] for f in features];addr=sum(book[q] for book,q in zip(books,inputs,strict=True))%len(table)
    support=all(m["support"][level][f][q] for f,q in zip(features,inputs,strict=True));v=table[addr] if support else 0.0;score+=v
    if trace:reads.append([level,"joint",features,inputs,addr,v,support])
  scores.append(score)
  if trace:heads.append({"intercept":bank["intercept"],"reads":reads,"score":score})
 if m["task"]=="regression":p=[];label=scores[0]
 elif m["task"]=="binary":
  q=sigmoid(scores[0]);p=[1-q,q];label=m["classes"][int(scores[0]>0)]
 else:
  q=[sigmoid(v) for v in scores];total=0.0
  for v in q:total+=v
  if not math.isfinite(total) or total<=0:raise FloatingPointError("OVR mass")
  p=[v/total for v in q];label=m["classes"][max(range(len(p)),key=p.__getitem__)]
 r={"scores":scores,"probabilities":p,"prediction":label}
 if trace:r["trace"]={"fine_codes":z,"heads":heads}
 return r
def ordinary_trace(r):
 t=r["trace"];return {"fine_codes":t["fine_codes"],"heads":[{"intercept":h["intercept"],"reads":[dict(zip(FIELDS,x,strict=True)) for x in h["reads"]],"score":h["score"]} for h in t["heads"]]}
def compact_trace(r):return {"read_fields":FIELDS,"fine_codes":r["trace"]["fine_codes"],"heads":r["trace"]["heads"]}
def restore_ordinary(c):
 if c["read_fields"]!=FIELDS:raise ValueError("Trace schema")
 return {"fine_codes":c["fine_codes"],"heads":[{"intercept":h["intercept"],"reads":[dict(zip(FIELDS,x,strict=True)) for x in h["reads"]],"score":h["score"]} for h in c["heads"]]}
def verify_trace(r):
 for h in r["trace"]["heads"]:
  v=h["intercept"]
  for x in h["reads"]:v+=x[5]
  assert bits([v])==bits([h["score"]])
 assert bits([h["score"] for h in r["trace"]["heads"]])==bits(r["scores"])
 return True
def json_trace(m,row,compact):
 r=calculate(m,row,True)
 return json.dumps(compact_trace(r) if compact else ordinary_trace(r),ensure_ascii=False,separators=(",",":"),allow_nan=False).encode()

