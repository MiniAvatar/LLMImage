import argparse
import time
from urllib.parse import urlsplit
from sources_routes04_meta import archive,initialize,get,MB,ledger,rows

pages={
    "tsinghua":"https://fi.ee.tsinghua.edu.cn/publications/?type=year",
    "wang":"https://mn.cs.tsinghua.edu.cn/xinwang/",
    "t2m":"https://mael-zys.github.io/T2M-GPT/vis_extend.html",
    "dietz":"https://cs.unh.edu/~dietz/publications/index.html",
    "know":"https://ict-goknow.github.io/KnowCoderA1/",
    "psearch":"https://github.com/iSEngLab/Psearch",
    "toolstar":"https://github.com/RUC-NLPIR/Tool-Star",
    "sprint":"https://github.com/Gyu-Seok-Lee/SPRINT_SIGIR26",
    "carl": "https://www.cs.emory.edu/~jyang71/",
    "fine": "https://opanhw.github.io/fine-unified-editing/",
    "trajectory": "https://ihbae.com/publication/lmtrajectory/",
    "du": "https://pure.qub.ac.uk/en/publications/reinforcement-learning-with-llms-interaction-for-distributed-diff/",
    "silo": "https://eprints.whiterose.ac.uk/id/eprint/231319/",
    "obella": "https://pure.qub.ac.uk/en/publications/obella-open-the-book-for-evaluating-long-form-large-language-mode/",
    "jiang": "https://wenqijiang.github.io/publications_by_type/",
    "symbol": "https://github.com/wingkerz/SymBOL",
    "zongxin": "https://z-x-yang.github.io/publications/",
    "dare": "https://dare.uva.nl/id/af603f03-3a4e-4a9b-9a2d-9f73194f63ea",
    "poly": "https://research.polyu.edu.hk/en/publications/co-evolution-of-large-language-models-and-configuration-strategie/",
    "zenodo": "https://zenodo.org/records/11441773",
    "pipe": "https://www.research-collection.ethz.ch/items/259d7d5c-e545-4f0b-bef5-8e859ad07e76",
    "uts": "https://opus.lib.uts.edu.au/handle/10453/197152",
    "selong": "https://opus.lib.uts.edu.au/handle/10453/196427",
    "path": "https://vbn.aau.dk/da/publications/dc4ef63d-e377-454b-bdc1-db041ef79472"
}

def fetch(selected):
    prior={x["url"] for x in rows(ledger) if "getaddrinfo failed" not in str(x.get("error",""))}
    for label,url in pages.items():
        if selected and label not in selected or url in prior:
            continue
        name=label+".html"
        if (archive/name).exists():
            continue
        get(url,name,limit=2*MB,document=True)
        time.sleep(9)

def manuscripts():
    identifiers="2504.07856 2507.01827 2603.05290 2510.11541 2508.00570 2510.09394 2506.08477 2510.11974 2510.11695 2511.08024 2510.25101 2505.16410 2506.05901 2503.23804 2601.12917 2504.18415 2510.09647 2502.10406 2407.16198 2603.26091 2410.05168 2411.18428 2406.09838 2310.06491".split()
    for ident in identifiers:
        name="preprint_"+ident+".html"
        if (archive/name).exists():
            continue
        if not get("https://papers.cool/arxiv/"+ident,name,limit=384*1024,document=True):
            break
        time.sleep(14)

if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("selected",nargs="*")
    parser.add_argument("--manuscripts",action="store_true")
    args=parser.parse_args()
    initialize()
    if args.manuscripts:
        manuscripts()
    else:
        fetch(args.selected)

