"""Publication-oriented figures; not fitted to observed results."""
def generate(out,overall,scenario,comparisons):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np
    from reconcile_campaign import SCENARIOS, DETECTORS
    plt.rcParams.update({"font.size":10,"axes.spines.top":False,"axes.spines.right":False,"pdf.fonttype":42})
    out.mkdir(exist_ok=True)
    def save(fig,name):
        fig.tight_layout()
        for ext in ("pdf","png"):
            fig.savefig(out/f"{name}.{ext}",dpi=300,bbox_inches="tight")
        plt.close(fig)
    fig,ax=plt.subplots(figsize=(6.4,3.4))
    vals=[r["conservative_coverage"] for r in overall]
    for i,v in enumerate(vals):
        if v is None: ax.text(i,3,"N/A",ha="center")
        else:
            ax.bar(i,v*100,color="#247A86",width=.64)
            ax.text(i,v*100+2,f"{v:.1%}",ha="center")
    ax.set(xticks=range(5),xticklabels=DETECTORS,ylabel="Conservative detection coverage (%)",ylim=(0,110))
    ax.set_yticks([0,25,50,75,100])
    save(fig,"detector_coverage")
    fig,ax=plt.subplots(figsize=(7.0,4.1))
    lookup={(r["scenario"],r["detector"]):r for r in scenario}
    matrix=np.array([[np.nan if lookup[s,d]["conservative_coverage"] is None else 100*lookup[s,d]["conservative_coverage"] for d in DETECTORS] for s in SCENARIOS])
    cmap=plt.get_cmap("Blues").copy();cmap.set_bad("#e5e7eb")
    im=ax.imshow(np.ma.masked_invalid(matrix),cmap=cmap,vmin=0,vmax=100,aspect="auto")
    for i in range(len(SCENARIOS)):
        for j in range(5):
            v=matrix[i,j]
            ax.text(j,i,"N/A" if np.isnan(v) else f"{v:.0f}%",ha="center",va="center",color="white" if v>60 else "#142532",fontsize=9)
    ax.set(xticks=range(5),xticklabels=DETECTORS,yticks=range(9),yticklabels=SCENARIOS)
    fig.colorbar(im,ax=ax,label="Coverage (%)")
    save(fig,"scenario_coverage")
    fig,ax=plt.subplots(figsize=(6.4,2.8))
    for i,r in enumerate(comparisons):
        v,lo,hi=(r[k] for k in ("paired_difference_pp","ci_lower_pp","ci_upper_pp"))
        if v is not None:
            if lo is not None: ax.plot([lo,hi],[i,i],color="#247A86",lw=2)
            ax.plot(v,i,"o",color="#247A86")
        else: ax.text(0,i,"Undefined",ha="left")
    ax.axvline(0,color="#6b7280",ls="--",lw=1)
    ax.set(yticks=range(len(comparisons)),yticklabels=[r["comparison"] for r in comparisons],xlabel="Paired coverage difference (percentage points)",xlim=(-102,102))
    save(fig,"paired_differences")
