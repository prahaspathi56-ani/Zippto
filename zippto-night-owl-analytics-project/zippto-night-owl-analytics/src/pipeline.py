"""Reproducible Zippto Night Owl analysis pipeline.
Run from repository root: python src/pipeline.py
"""
from pathlib import Path
import zipfile, json, warnings
import numpy as np
import pandas as pd
from scipy import stats

ROOT = Path(__file__).resolve().parents[1]
ZIP_PATH = ROOT / "data" / "1797833337810-zippto_night_owl_v1.1.zip"
OUT = ROOT / "outputs"
OUT.mkdir(exist_ok=True)
LAUNCH = pd.Timestamp("2026-09-28 00:00:00")
RNG = np.random.default_rng(20261225)


def load_csv(zf, name):
    return pd.read_csv(zf.open(name))


def bootstrap_diff(a, b, reps=3000, alpha=0.05):
    """Welch-style independent-user bootstrap CI for difference in means a-b."""
    a = np.asarray(a, dtype=float); b = np.asarray(b, dtype=float)
    diffs = np.empty(reps)
    for i in range(reps):
        diffs[i] = RNG.choice(a, len(a), replace=True).mean() - RNG.choice(b, len(b), replace=True).mean()
    return float(a.mean()-b.mean()), [float(x) for x in np.quantile(diffs,[alpha/2,1-alpha/2])]


def cluster_boot_order_diff(df, metric, reps=1200):
    """Customer-cluster bootstrap for order-level metric difference (treatment-control)."""
    grouped = {g:{cid:x[metric].to_numpy() for cid,x in d.groupby('customer_id')}
               for g,d in df.groupby('experiment_group')}
    samples=[]
    for _ in range(reps):
        vals=[]
        for g in ['free_delivery','control']:
            keys=list(grouped[g])
            chosen=RNG.choice(keys,len(keys),replace=True)
            vals.append(np.concatenate([grouped[g][k] for k in chosen]).mean())
        samples.append(vals[0]-vals[1])
    return [float(x) for x in np.quantile(samples,[.025,.975])]


def main():
    with zipfile.ZipFile(ZIP_PATH) as z:
        raw = load_csv(z,"orders.csv")
        customers = load_csv(z,"customers.csv")
        stores = load_csv(z,"stores.csv")
        assignment = load_csv(z,"experiment_assignment.csv")
        rider_costs = load_csv(z,"cost_rider_by_hour.csv")
        cost = json.loads(z.read("cost_sheet.json"))

    raw_rows=len(raw)
    raw['is_test']=raw['is_test'].astype(str).str.lower().eq('true')
    raw['utc_raw']=raw['created_at'].astype(str).str.endswith('Z')
    # Dataset contract: Z-suffixed legacy POS timestamps are UTC; naive app timestamps are IST.
    ts=raw['created_at'].astype(str).str.replace('Z','',regex=False)
    raw['created_ist']=pd.to_datetime(ts,errors='coerce')
    raw.loc[raw.utc_raw,'created_ist'] += pd.Timedelta(hours=5,minutes=30)
    raw['city_clean']=raw['city'].astype(str).str.strip().str.lower().map({
        'bombay':'Mumbai','mumbai':'Mumbai','bengaluru':'Bengaluru','bangalore':'Bengaluru','blr':'Bengaluru',
        'gurgaon':'Gurugram','gurugram':'Gurugram','hyderabad':'Hyderabad','hyd':'Hyderabad'})

    # Deduplicate on business key. App record is retained where both app and legacy POS copies exist.
    dedup=raw.sort_values(['order_id','source_system'],kind='stable').drop_duplicates('order_id',keep='first').copy()
    dup_removed=raw_rows-len(dedup)
    refunds=dedup[dedup.status.eq('REFUNDED')].copy()
    refunds['base_order_id']=refunds.order_id.str.replace(r'-R$','',regex=True)
    refund_by_order=refunds.groupby('base_order_id').gmv.sum().abs().rename('refund_gmv')
    nonrefund=dedup[~dedup.status.eq('REFUNDED')].copy()
    nonrefund=nonrefund.merge(refund_by_order,left_on='order_id',right_index=True,how='left')
    nonrefund['refund_gmv']=nonrefund.refund_gmv.fillna(0.0)
    nonrefund['net_gmv']=nonrefund.gmv-nonrefund.refund_gmv
    nonrefund['date']=nonrefund.created_ist.dt.date
    nonrefund['hour']=nonrefund.created_ist.dt.hour
    nonrefund['band']=np.where(nonrefund.hour.lt(4),'Night','Day')
    nonrefund['week']=nonrefund.created_ist.dt.to_period('W-SUN').astype(str)

    delivered_test=dedup[(dedup.status.eq('DELIVERED')) & dedup.is_test]
    clean=nonrefund[(nonrefund.status.eq('DELIVERED')) & (~nonrefund.is_test)].copy()
    since=clean[clean.created_ist.ge(LAUNCH)].copy()
    rider_costs=rider_costs.set_index('hour').rider_cost_per_order
    since['rider_cost']=since.hour.map(rider_costs)
    since['net_revenue']=cost['gross_margin_on_goods']*(since.gmv-since.discount)+since.delivery_fee
    since['packaging_cost']=cost['packaging_cost_per_order']
    since['variable_cm']=since.net_revenue-since.rider_cost-since.packaging_cost

    stores['night_enabled']=stores.night_enabled.astype(str).str.lower().eq('true')
    night_stores=stores[stores.night_enabled].copy()
    last_date=since.created_ist.max().normalize()
    nights=pd.date_range(LAUNCH.normalize(),last_date,freq='D')
    store_nights=pd.MultiIndex.from_product([night_stores.store_id,nights],names=['store_id','night_date']).to_frame(index=False)
    store_nights=store_nights.merge(night_stores[['store_id','city']],on='store_id',how='left')
    store_nights['date']=store_nights.night_date.dt.date
    night_counts=since[since.band.eq('Night')].groupby(['store_id','date']).size().rename('orders').reset_index()
    store_nights=store_nights.merge(night_counts,on=['store_id','date'],how='left')
    store_nights['orders']=store_nights.orders.fillna(0).astype(int)
    store_nights['fixed_cost']=cost['night_store_cost_per_store_per_night_inr']
    store_nights['allocated_per_order']=np.where(store_nights.orders.gt(0),store_nights.fixed_cost/store_nights.orders,0.0)
    alloc=store_nights.set_index(['store_id','date']).allocated_per_order
    # A zero-order store-night cannot allocate its fixed cost to its own orders.
    # To keep the full fixed-cost pool in per-order and experiment metrics, spread
    # those empty-night costs across all night orders in the same city.
    zero_cost_by_city=store_nights.loc[store_nights.orders.eq(0)].groupby('city').fixed_cost.sum().to_dict()
    city_night_orders=since[since.band.eq('Night')].groupby('city_clean').size().to_dict()
    since['night_store_cost_alloc']=0.0
    night_mask=since.band.eq('Night')
    base_alloc=[alloc.get((r.store_id,r.date),0.0) for r in since.loc[night_mask].itertuples()]
    empty_alloc=[zero_cost_by_city.get(r.city_clean,0.0)/city_night_orders.get(r.city_clean,1) for r in since.loc[night_mask].itertuples()]
    since.loc[night_mask,'night_store_cost_alloc']=np.array(base_alloc)+np.array(empty_alloc)
    since['contribution_margin']=since.variable_cm-since.night_store_cost_alloc

    # Core answer metrics
    city_gmv=since.groupby('city_clean').agg(gmv=('gmv','sum'),refund_gmv=('refund_gmv','sum'),net_gmv=('net_gmv','sum')).sort_values('net_gmv',ascending=False).reset_index()
    band_metrics=since.groupby('band').agg(orders=('order_id','size'),gmv=('gmv','sum'),aov=('gmv','mean'),refund_gmv=('refund_gmv','sum'),ontime=('delivered_minutes',lambda x: np.nan)).reset_index()
    band_metrics['ontime_pct']=since.assign(ontime=since.delivered_minutes.le(since.promised_minutes)).groupby('band').ontime.mean().reindex(band_metrics.band).to_numpy()*100
    band_metrics['refund_rate_pct']=band_metrics.refund_gmv/band_metrics.gmv*100
    # Fully loaded CM: night store cost is the entire fixed-cost pool, including empty store-nights.
    cm_rows=[]
    for band,g in since.groupby('band'):
        fixed=store_nights.fixed_cost.sum() if band=='Night' else 0.0
        cm_rows.append({'band':band,'orders':len(g),'net_revenue':g.net_revenue.sum(),'rider_cost':g.rider_cost.sum(),
                        'packaging_cost':g.packaging_cost.sum(),'night_store_cost':fixed,
                        'contribution_total':g.variable_cm.sum()-fixed,
                        'contribution_per_order':(g.variable_cm.sum()-fixed)/len(g)})
    cm_band=pd.DataFrame(cm_rows)
    cm_city=since[since.band.eq('Night')].groupby('city_clean').agg(orders=('order_id','size'),variable_cm=('variable_cm','sum')).reset_index()
    fixed_city=store_nights.groupby('city').fixed_cost.sum().rename('night_store_cost').reset_index()
    cm_city=cm_city.merge(fixed_city,left_on='city_clean',right_on='city',how='left').drop(columns='city')
    cm_city['contribution_total']=cm_city.variable_cm-cm_city.night_store_cost
    cm_city['contribution_per_order']=cm_city.contribution_total/cm_city.orders
    cm_city=cm_city.sort_values('contribution_per_order')
    hourly=since.groupby(['city_clean','hour']).agg(orders=('order_id','size'),gmv=('gmv','sum'),net_revenue=('net_revenue','sum'),
        rider_cost=('rider_cost','sum'),packaging_cost=('packaging_cost','sum'),store_cost_alloc=('night_store_cost_alloc','sum'),
        contribution=('contribution_margin','sum')).reset_index()
    hourly['contribution_per_order']=hourly.contribution/hourly.orders

    # Repeat rate and experiment cohort
    night_customer_counts=since[since.band.eq('Night')].groupby('customer_id').size()
    repeat_rate=float((night_customer_counts.ge(2)).mean())
    exp=assignment.copy()
    exp['assigned_at']=pd.to_datetime(exp.assigned_at)
    night_exp=since[since.band.eq('Night')].merge(exp[['customer_id','experiment_group']],on='customer_id',how='inner')
    exp_users=exp.groupby('experiment_group').customer_id.nunique().to_dict()
    exp_rows=[]
    for grp in ['free_delivery','control']:
        sub=night_exp[night_exp.experiment_group.eq(grp)]
        exp_rows.append({'experiment_group':grp,'assigned_users':exp_users[grp],'night_orders':len(sub),
                         'conversion_pct':sub.customer_id.nunique()/exp_users[grp]*100,
                         'orders_per_assigned_user':len(sub)/exp_users[grp],
                         'aov':sub.gmv.mean(),'cm_per_order_fully_loaded':sub.contribution_margin.mean(),
                         'cm_per_assigned_user':sub.contribution_margin.sum()/exp_users[grp],
                         'variable_cm_per_order':sub.variable_cm.mean()})
    exp_summary=pd.DataFrame(exp_rows)
    user_counts=night_exp.groupby(['experiment_group','customer_id']).size()
    user_metrics={}
    user_cm=night_exp.groupby(['experiment_group','customer_id']).contribution_margin.sum()
    for grp in ['free_delivery','control']:
        ids=exp.loc[exp.experiment_group.eq(grp),'customer_id'].tolist()
        user_metrics[grp]=pd.DataFrame({'customer_id':ids,
            'night_orders':[int(user_counts.get((grp,c),0)) for c in ids],
            'cm':[float(user_cm.get((grp,c),0.0)) for c in ids]})
    free=user_metrics['free_delivery']; control=user_metrics['control']
    conversion_effect,conversion_ci=bootstrap_diff((free.night_orders>0).astype(float),(control.night_orders>0).astype(float))
    frequency_effect,frequency_ci=bootstrap_diff(free.night_orders,control.night_orders)
    cm_user_effect,cm_user_ci=bootstrap_diff(free.cm,control.cm)
    p_conversion=stats.ttest_ind((free.night_orders>0).astype(float),(control.night_orders>0).astype(float),equal_var=False).pvalue
    p_frequency=stats.ttest_ind(free.night_orders,control.night_orders,equal_var=False).pvalue
    p_cm_user=stats.ttest_ind(free.cm,control.cm,equal_var=False).pvalue
    aov_ci=cluster_boot_order_diff(night_exp,'gmv')
    cm_order_ci=cluster_boot_order_diff(night_exp,'contribution_margin')
    # Randomisation balance by customer city
    balance=exp.merge(customers[['customer_id','city','signup_date']],on='customer_id',how='left')
    city_tab=pd.crosstab(balance.city,balance.experiment_group)
    city_chi=stats.chi2_contingency(city_tab)
    # Weekly treatment/control night orders per assigned user; fixed cohort denominator.
    weekly=night_exp.groupby(['week','experiment_group']).agg(orders=('order_id','size'),aov=('gmv','mean'),cm_per_order=('contribution_margin','mean')).reset_index()
    weekly_p=weekly.pivot(index='week',columns='experiment_group',values='orders').fillna(0)
    for grp in ['free_delivery','control']:
        weekly_p[grp+'_per_user']=weekly_p[grp]/exp_users[grp]
    weekly_p['lift_pct']=(weekly_p.free_delivery_per_user/weekly_p.control_per_user-1)*100
    weekly_p=weekly_p.reset_index()
    trend=stats.linregress(np.arange(len(weekly_p)),weekly_p.lift_pct)

    # Bonus 1: daytime ordering by customers who also order at night vs customers with no night orders.
    customer_day_night=since.groupby('customer_id').agg(
        night_orders=('band',lambda x:int((x=='Night').sum())),
        day_orders=('band',lambda x:int((x=='Day').sum()))).reset_index()
    night_users_day=customer_day_night.loc[customer_day_night.night_orders.gt(0),'day_orders'].to_numpy()
    day_only_users_day=customer_day_night.loc[customer_day_night.night_orders.eq(0),'day_orders'].to_numpy()
    day_user_diff,day_user_ci=bootstrap_diff(night_users_day,day_only_users_day)
    bonus_day={
        'night_users':int(len(night_users_day)), 'customers_without_night_orders':int(len(day_only_users_day)),
        'day_orders_per_night_user':float(night_users_day.mean()),
        'day_orders_per_customer_without_night_orders':float(day_only_users_day.mean()),
        'difference_night_minus_no_night':day_user_diff,'difference_95ci':day_user_ci,
        'night_users_with_any_day_order_pct':float((night_users_day>0).mean()*100),
        'customers_without_night_orders_with_any_day_order_pct':float((day_only_users_day>0).mean()*100),
        'welch_p':float(stats.ttest_ind(night_users_day,day_only_users_day,equal_var=False).pvalue)
    }
    # Bonus 2: transparent linear-trend baseline forecast for the next four weeks.
    weekly_night=since[since.band.eq('Night')].groupby('week').size().reset_index(name='night_orders')
    x=np.arange(1,len(weekly_night)+1,dtype=float); y=weekly_night.night_orders.to_numpy(dtype=float)
    forecast_fit=stats.linregress(x,y); residual=y-(forecast_fit.intercept+forecast_fit.slope*x)
    residual_sd=float(np.sqrt(np.sum(residual**2)/(len(x)-2)))
    forecast_rows=[]
    for h in range(1,5):
        xx=len(x)+h; pred=float(forecast_fit.intercept+forecast_fit.slope*xx)
        se=residual_sd*np.sqrt(1+1/len(x)+(xx-x.mean())**2/np.sum((x-x.mean())**2))
        tcrit=float(stats.t.ppf(.975,len(x)-2))
        forecast_rows.append({'forecast_week_ahead':h,'predicted_night_orders':pred,
                              'prediction_lower_95':max(0.0,pred-tcrit*se),'prediction_upper_95':pred+tcrit*se})
    forecast=pd.DataFrame(forecast_rows)
    forecast.to_csv(OUT/'night_demand_forecast_4w.csv',index=False)
    (OUT/'bonus_daytime_crossover.json').write_text(json.dumps(bonus_day,indent=2))

    # Data-quality audit, before/after counts.
    canonical={'Bengaluru','Mumbai','Gurugram','Hyderabad'}
    quality=pd.DataFrame([
        ['Duplicate order rows',raw_rows,int(dup_removed),len(dedup),'Deduplicate by order_id; prefer app copy after timestamp normalization.'],
        ['Non-canonical city labels',int((~raw.city.isin(canonical)).sum()),int((~dedup.city.isin(canonical)).sum()),int(dedup.city_clean.nunique()),'Trim, lowercase, map known aliases to four canonical cities.'],
        ['UTC-stamped timestamps',int(raw.utc_raw.sum()),int(dedup.utc_raw.sum()),int((dedup.created_ist.notna()).sum()),'Convert Z-suffixed legacy POS timestamps UTC→IST (+05:30); naive app timestamps remain IST.'],
        ['Refund rows',int((raw.status=='REFUNDED').sum()),len(refunds),len(refunds),'Keep as separate negative rows; deduplicate then link -R to base order_id.'],
        ['Test orders',int(raw.is_test.sum()),int(dedup.is_test.sum()),len(dedup)-int(dedup.is_test.sum()),'Exclude is_test=True after deduplication.'],
        ['Delivered test orders',int(((raw.status=='DELIVERED')&raw.is_test).sum()),len(delivered_test),len(clean),'Exclude delivered test orders; retain only delivered non-test orders for core questions.']
    ],columns=['issue','raw_rows_or_records','after_dedup_or_cleaning','final_reference_count','fix'])
    quality.to_csv(OUT/'data_quality_audit.csv',index=False)
    city_gmv.to_csv(OUT/'net_gmv_by_city.csv',index=False)
    band_metrics.to_csv(OUT/'night_day_metrics.csv',index=False)
    cm_band.to_csv(OUT/'contribution_by_band.csv',index=False)
    cm_city.to_csv(OUT/'night_contribution_by_city.csv',index=False)
    hourly.to_csv(OUT/'hourly_city_unit_economics.csv',index=False)
    store_nights.to_csv(OUT/'store_night_cost_audit.csv',index=False)
    exp_summary.to_csv(OUT/'experiment_summary.csv',index=False)
    weekly_p.to_csv(OUT/'experiment_weekly.csv',index=False)
    clean.to_csv(OUT/'clean_delivered_all_weeks.csv',index=False)
    since.to_csv(OUT/'clean_delivered_since_launch.csv',index=False)

    # Twelve answers with executable query/calculation descriptions.
    q2='SELECT city, SUM(gmv) - SUM(refund_gmv) AS net_gmv FROM delivered_since_launch GROUP BY city ORDER BY net_gmv DESC;'
    qtab=[
        [1,'Cleaned delivered orders (all 16 weeks)',len(clean),'COUNT(*) FROM clean_delivered_all_weeks;'],
        [2,'Net GMV by city since launch',city_gmv.to_dict('records'),q2],
        [3,'Night order share since launch (%)',float((since.band=='Night').mean()*100),'100.0 * SUM(CASE WHEN hour BETWEEN 0 AND 3 THEN 1 ELSE 0 END) / COUNT(*)'],
        [4,'Average GMV: night vs day',band_metrics[['band','aov']].to_dict('records'),'SELECT band, AVG(gmv) FROM delivered_since_launch GROUP BY band;'],
        [5,'On-time delivery: night vs day (%)',band_metrics[['band','ontime_pct']].to_dict('records'),'100.0 * AVG(CASE WHEN delivered_minutes <= promised_minutes THEN 1.0 ELSE 0.0 END) GROUP BY band;'],
        [6,'Contribution margin per order: night vs day',cm_band[['band','orders','net_revenue','rider_cost','packaging_cost','night_store_cost','contribution_per_order']].to_dict('records'),'(SUM(0.22*(gmv-discount)+delivery_fee-rider_cost-packaging_cost)-night_store_cost_pool)/orders;'],
        [7,'City with most negative night CM/order',cm_city.iloc[0][['city_clean','contribution_per_order']].to_dict(),'SELECT city, contribution_total/orders FROM night_city_economics ORDER BY contribution_total/orders ASC LIMIT 1;'],
        [8,'Night repeat rate (%)',repeat_rate*100,'100.0 * COUNT(customers with >=2 night orders) / COUNT(customers with >=1 night order);'],
        [9,'Refund rate: night vs day (%)',band_metrics[['band','refund_rate_pct']].to_dict('records'),'100.0 * SUM(refund_gmv) / SUM(gmv) GROUP BY band;'],
        [10,'Duplicate order rows removed',dup_removed,'COUNT(*) - COUNT(DISTINCT order_id) on raw orders;'],
        [11,'Raw UTC-stamped timestamp rows',int(raw.utc_raw.sum()),"COUNT(*) WHERE created_at LIKE '%Z';"],
        [12,'Night orders per assigned user and lift',exp_summary[['experiment_group','assigned_users','night_orders','orders_per_assigned_user']].to_dict('records')+ [{'lift_pct':float((exp_summary.iloc[0].orders_per_assigned_user/exp_summary.iloc[1].orders_per_assigned_user-1)*100)}],'night_orders_in_group / all_assigned_users_in_group; lift = (treatment/control - 1)*100;']
    ]
    pd.DataFrame(qtab,columns=['question','metric','answer','query_or_calculation']).to_json(OUT/'twelve_answers.json',orient='records',indent=2)
    exp_detail={
      'randomisation':{'assigned_users':int(len(exp)),'group_sizes':{k:int(v) for k,v in exp_users.items()},'city_chi_square':float(city_chi.statistic),'city_balance_p_value':float(city_chi.pvalue)},
      'effects':{
        'conversion_percentage_point_difference':conversion_effect*100,'conversion_95ci_pp':[x*100 for x in conversion_ci],'conversion_welch_p':float(p_conversion),
        'frequency_orders_per_user_difference':frequency_effect,'frequency_95ci':frequency_ci,'frequency_welch_p':float(p_frequency),
        'aov_difference_treatment_minus_control':float(night_exp[night_exp.experiment_group.eq('free_delivery')].gmv.mean()-night_exp[night_exp.experiment_group.eq('control')].gmv.mean()),'aov_95ci_cluster':aov_ci,
        'cm_per_order_difference_treatment_minus_control':float(night_exp[night_exp.experiment_group.eq('free_delivery')].contribution_margin.mean()-night_exp[night_exp.experiment_group.eq('control')].contribution_margin.mean()),'cm_per_order_95ci_cluster':cm_order_ci,
        'cm_per_assigned_user_difference':cm_user_effect,'cm_per_assigned_user_95ci':cm_user_ci,'cm_per_assigned_user_welch_p':float(p_cm_user)},
      'novelty':{'weekly_lift_pct':weekly_p[['week','lift_pct']].to_dict('records'),'lift_slope_pp_per_week':float(trend.slope),'slope_p_value':float(trend.pvalue)},
      'bonus_daytime_crossover':bonus_day,
      'bonus_forecast':{'model':'linear trend over 8 weekly night-order totals; 95% prediction interval','slope_orders_per_week':float(forecast_fit.slope),'trend_p_value':float(forecast_fit.pvalue),'forecast':forecast.to_dict('records')}
    }
    (OUT/'experiment_inference.json').write_text(json.dumps(exp_detail,indent=2))
    print('PIPELINE COMPLETE')
    print('Delivered all weeks:',len(clean),'Delivered since launch:',len(since))
    print('Night share:',round((since.band=='Night').mean()*100,2),'%')
    print('CM band:',cm_band[['band','contribution_per_order']].to_dict('records'))
    print('CM city:',cm_city[['city_clean','contribution_per_order']].to_dict('records'))
    print('Experiment:',exp_summary.to_dict('records'))
    print('Inference:',json.dumps(exp_detail,indent=2))

if __name__=='__main__': main()
