"""Run with python test_bear_research.py (pandas, numpy). Extract pure functions without Streamlit."""
import ast
from pathlib import Path
import pandas as pd
import numpy as np
src=Path(__file__).with_name('app.py').read_text()
tree=ast.parse(src)
funcs={'align_fng_to_taiwan_dates','identify_bear_episodes','bear_event_statistics','sync_latest_sources'}
ns={'pd':pd,'np':np}
exec(compile(ast.Module(body=[n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name in funcs],type_ignores=[]),'app-functions','exec'),ns)
idx=pd.bdate_range('2024-01-01',periods=12)
x=pd.Series([100,110,100,87,70,74,84,85,65,60,70,80],index=idx)
e=ns['identify_bear_episodes'](x)
assert len(e)==2 and e.iloc[0].Peak==idx[1] and e.iloc[0].Trough==idx[4] and e.iloc[0].Breach==idx[3]
assert abs(e.iloc[0].Drawdown-(70/110-1))<1e-12
assert e.iloc[1].Confirmed
assert len(ns['identify_bear_episodes'](x,reset_mode='回到前高才結束'))==1
assert not ns['identify_bear_episodes'](x,reset_mode='回到前高才結束').iloc[0].Confirmed
f=pd.DataFrame({'Date':idx,'FearGreed':range(12),'Rating':'fear','Source':'test'})
a=ns['align_fng_to_taiwan_dates'](idx,f)
assert pd.isna(a.iloc[0].FearGreed) and a.iloc[4].FearGreed==3
assert pd.isna(ns['align_fng_to_taiwan_dates']([idx[-1]+pd.Timedelta(days=8)],f).iloc[0].FearGreed)
s,d=ns['bear_event_statistics'](x,f,e)
assert s.iloc[0]['低點']==3 and s.iloc[0]['低點後5日']==8
assert pd.isna(s.iloc[0]['低點後20日'])
s2,d2=ns['bear_event_statistics'](x,f.iloc[:0],e)
assert s2['低點'].isna().all()
print('PASS: episodes, confirmation, alignment, missing and forward data')
