"""业务路由汇总：所有模块共用一套资源路由，由领域服务完成分派。"""
from __future__ import annotations

from app.routers import aliquot, cross_module, resource

# 固定前缀的路由先注册，通用资源路由（/api/{module}/...）最后兜底，
# 否则 /api/aliquot/availability、/api/cross/annual-summary 会被动态段吞掉。
ROUTERS = [aliquot, cross_module, resource]
