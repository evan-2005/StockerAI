import steady from '../../scenarios/S1-clean-steady.json' with {type:'json'};
import campaign from '../../scenarios/S3-campaign-transfer.json' with {type:'json'};
import shift from '../../scenarios/S5-regime-break.json' with {type:'json'};


export const sellers = [
  {name:'Rumah Rapi', category:'Household essentials', place:'Petaling Jaya', scenario:'Steady demand', fixture:steady, items:['Dish soap','Laundry mesh bag','Floor cleaner']},
  {name:'Seri Studio', category:'Beauty', place:'Kuala Lumpur', scenario:'Campaign transfer', fixture:campaign, items:['Face cleanser','Lip tint','Sunscreen']},
  {name:'Kabel Kita', category:'Phone accessories', place:'Johor Bahru', scenario:'Demand shift', fixture:shift, items:['USB-C cable','Phone stand','Power bank']}
];
