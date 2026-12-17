const sectionPaths={
 mmu:'/mmu',
 buyers:'/buyers',hashtags:'/hashtags',missing:'/missing-items',refunds:'/refunds',
 hashtag_refunds:'/hashtag-refunds',billing_sync:'/billing-sync',
} as const;

export type WorkspaceTab=keyof typeof sectionPaths;
export type BuyerTab='packing'|'refunds';
export type WorkspaceRoute={
 tab:WorkspaceTab;buyerId?:string;profile:BuyerTab;hashtag:string;orderScope?:string;search:string;offset:number;orders:string[];
};

export function sectionRoute(tab:WorkspaceTab):WorkspaceRoute{
 return {tab,profile:'packing',hashtag:'',search:'',offset:0,orders:[]};
}

export function readWorkspaceRoute():WorkspaceRoute{
 const {pathname,search}=window.location;
 const params=new URLSearchParams(search);
 const buyerPath=/^\/buyers\/([^/]+)(?:\/(packing|refunds))?\/?$/.exec(pathname);
 const section=(Object.keys(sectionPaths) as WorkspaceTab[]).find(key=>sectionPaths[key]===pathname.replace(/\/$/,''));
 const from=params.get('from');
 const tab=buyerPath&&(from==='hashtags'||from==='refunds'||from==='missing'||from==='mmu')?from:section||'buyers';
 const route=sectionRoute(tab);
 route.hashtag=tab==='hashtags'?(params.get('hashtag')||'').slice(0,100):'';
 if(tab==='hashtags')route.orderScope=(params.get('orderId')||'').slice(0,100)||undefined;
 route.search=(params.get('q')||'').slice(0,100);
 const page=Number(params.get('page'));
 route.offset=Number.isInteger(page)&&page>1&&page<100000?(page-1)*60:0;
 if(buyerPath){
  try{route.buyerId=decodeURIComponent(buyerPath[1])}catch{return route}
  route.profile=buyerPath[2]==='refunds'?'refunds':'packing';
  route.orders=[...new Set(params.getAll('order').filter(id=>id.length>0&&id.length<=100))].slice(0,100);
 }
 return route;
}

export function workspacePath(route:WorkspaceRoute){
 const params=new URLSearchParams();
 if(route.buyerId&&route.tab!=='buyers')params.set('from',route.tab);
 if(route.hashtag)params.set('hashtag',route.hashtag);
 if(route.orderScope)params.set('orderId',route.orderScope);
 if(route.search)params.set('q',route.search);
 if(route.offset)params.set('page',String(route.offset/60+1));
 if(route.buyerId)for(const id of route.orders)params.append('order',id);
 const path=route.buyerId?'/buyers/'+encodeURIComponent(route.buyerId)+'/'+route.profile:sectionPaths[route.tab];
 return path+(params.size?'?'+params:'');
}
