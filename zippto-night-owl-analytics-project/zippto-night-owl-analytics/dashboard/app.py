from pathlib import Path
import zipfile
import pandas as pd
import streamlit as st
import plotly.express as px

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'outputs'
ZIP=ROOT/'data'/'1797833337810-zippto_night_owl_v1.1.zip'

st.set_page_config(page_title='Zippto Night Owl | Analytics',page_icon='🌙',layout='wide')
st.title('🌙 Zippto Night Owl Analytics')
st.caption('Night-time demand, unit economics and free-delivery experiment | 28 Sep–22 Nov 2026')

@st.cache_data
def load_data():
    p=OUT/'clean_delivered_since_launch.csv'
    if not p.exists():
        st.error('Processed data not found. Run `python src/pipeline.py` from the repository root first.')
        st.stop()
    df=pd.read_csv(p,parse_dates=['created_ist'])
    with zipfile.ZipFile(ZIP) as z:
        exp=pd.read_csv(z.open('experiment_assignment.csv'))
    return df.merge(exp[['customer_id','experiment_group']],on='customer_id',how='left')

df=load_data()
df['week']=df.created_ist.dt.to_period('W-SUN').astype(str)
df['date']=df.created_ist.dt.date

st.sidebar.header('Dashboard filters')
cities=st.sidebar.multiselect('City',sorted(df.city_clean.dropna().unique()),default=sorted(df.city_clean.dropna().unique()))
bands=st.sidebar.multiselect('Hour band', ['Night','Day'],default=['Night','Day'])
weeks=st.sidebar.multiselect('Week',sorted(df.week.unique()),default=sorted(df.week.unique()))
groups=st.sidebar.multiselect('Experiment group',['free_delivery','control'],default=['free_delivery','control'])
selected_hours=st.sidebar.multiselect('Hour of day',sorted(df.hour.unique()),default=sorted(df.hour.unique()))
f=df[df.city_clean.isin(cities)&df.band.isin(bands)&df.week.isin(weeks)&df.experiment_group.isin(groups)&df.hour.isin(selected_hours)].copy()
if f.empty:
    st.warning('No orders match these filters. Adjust the sidebar selections.')
    st.stop()

orders=len(f); gmv=f.gmv.sum(); aov=f.gmv.mean(); cm=f.contribution_margin.mean()
repeat=f.groupby('customer_id').size().ge(2).mean()*100
ontime=f.delivered_minutes.le(f.promised_minutes).mean()*100
cols=st.columns(6)
for col,label,value in zip(cols,['Delivered orders','GMV','AOV','CM / order','Repeat rate','On-time %'],
    [f'{orders:,}',f'₹{gmv:,.0f}',f'₹{aov:,.2f}',f'₹{cm:,.2f}',f'{repeat:.1f}%',f'{ontime:.1f}%']):
    col.metric(label,value)

left,right=st.columns(2)
with left:
    trend=f.groupby('week').agg(orders=('order_id','count'),gmv=('gmv','sum')).reset_index()
    st.subheader('Weekly order trend')
    st.plotly_chart(px.line(trend,x='week',y='orders',markers=True),use_container_width=True)
with right:
    city=f.groupby('city_clean').agg(cm=('contribution_margin','mean'),orders=('order_id','count')).reset_index()
    st.subheader('Contribution margin per order by city')
    st.plotly_chart(px.bar(city,x='city_clean',y='cm',color='cm',hover_data=['orders']),use_container_width=True)

left,right=st.columns(2)
with left:
    st.subheader('Orders by hour')
    h=f.groupby('hour').size().rename('orders').reset_index()
    st.plotly_chart(px.bar(h,x='hour',y='orders'),use_container_width=True)
with right:
    st.subheader('Experiment group comparison')
    e=f[f.band.eq('Night')].groupby('experiment_group').agg(orders=('order_id','count'),aov=('gmv','mean'),cm_per_order=('contribution_margin','mean')).reset_index()
    st.dataframe(e.style.format({'aov':'₹{:,.2f}','cm_per_order':'₹{:,.2f}'}),use_container_width=True,hide_index=True)

st.subheader('Bonus: four-week night demand baseline')
forecast_path=OUT/'night_demand_forecast_4w.csv'
if forecast_path.exists():
    fc=pd.read_csv(forecast_path)
    st.plotly_chart(px.line(fc,x='forecast_week_ahead',y='predicted_night_orders',markers=True,
        error_y=fc.prediction_upper_95-fc.predicted_night_orders,
        error_y_minus=fc.predicted_night_orders-fc.prediction_lower_95),use_container_width=True)
    st.caption('Exploratory linear trend from eight weekly totals; prediction intervals are wide.')

st.subheader('Drill-down: store and order detail')
stores=sorted(f.store_id.dropna().unique())
store=st.selectbox('Select store', ['All stores']+stores)
detail=f if store=='All stores' else f[f.store_id.eq(store)]
st.caption(f'{len(detail):,} delivered orders in the current drill-down')
show=['order_id','created_ist','city_clean','store_id','customer_id','hour','band','experiment_group','gmv','discount','delivery_fee','rider_cost','packaging_cost','night_store_cost_alloc','contribution_margin','promised_minutes','delivered_minutes']
st.dataframe(detail[show].sort_values('created_ist',ascending=False),use_container_width=True,height=420)
st.download_button('Download filtered rows (CSV)',detail[show].to_csv(index=False).encode(),file_name='zippto_filtered_orders.csv',mime='text/csv')
st.caption('Definitions: Night = 00:00–03:59 IST. CM includes allocated night store cost; the fixed cost pool includes store-nights with zero orders.')
