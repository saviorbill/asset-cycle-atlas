# -*- coding: utf-8 -*-
"""一键更新：重算市场聚合 + 行业主题 + 生成网站数据。

用法：python3 run.py [--site-only]（--site-only 跳过周报 build_weekly_report 与公众号版 build_mp_report）
"""
import os, sys, subprocess

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = os.path.join(HERE, "src")
PY = "/usr/bin/python3"


def run(script):
    print(f"\n===== 运行 {script} =====")
    r = subprocess.run([PY, script], cwd=SRC)
    if r.returncode != 0:
        print(f"[失败] {script}")
        sys.exit(r.returncode)


if __name__ == "__main__":
    run("build_market_agg.py")
    run("build_industry.py")
    run("build_web_data.py")
    run("build_nsf.py")
    run("build_state_score.py")
    run("build_fundamentals.py")
    run("build_hist_stats.py")
    run("build_iv_index.py")
    run("build_sentiment.py")
    run("fetch_index_val.py")
    run("import_afg_macro.py")
    run("build_factor_panel.py")
    run("build_indexsix.py")
    run("select_etf.py")
    run("build_alloc.py")
    run("fetch_cmdty.py")
    run("build_cta.py")
    run("build_option.py")
    run("build_ptimeline.py")
    run("build_phase.py")
    run("build_global.py")
    run("fetch_gold_brent.py")
    run("build_gold.py")
    run("build_silver_six.py")
    run("build_metal_kline.py")
    run("build_paper.py")
    site_only = "--site-only" in sys.argv
    if not site_only:
        run("build_weekly_report.py")
    run("build_weekly_changes.py")
    run("build_sector_weekly.py")
    run("build_sector_rotation.py")
    run("build_sector_strat.py")
    if not site_only:
        run("build_mp_report.py")
    run("build_factor_factory.py")
    run("build_regime_ic.py")
    run("build_astate.py")
    run("build_silver.py")
    run("build_btc.py")
    run("build_home.py")
    run("build_corr.py")
    run("build_riskret.py")
    run("build_ml_model.py")
    run("build_models_extra.py")
    run("build_pattern_scenarios.py")
    run("build_conclusion.py")
    run("build_recommendations.py")
    run("build_sector_city.py")
    run("build_strategy_monitor.py")
    run("fetch_catalyst_news.py")
    run("build_catalyst_pool.py")
    run("export_quant_desktop.py")
    run("log_recommendation.py")
    run("score_recommendations.py")
    run("bump_asset_versions.py")
    print("\n✅ 全部完成。")
    print("   网站应用：打开 web/index.html")
    print("   复盘报告：dashboard/review_report.html")
