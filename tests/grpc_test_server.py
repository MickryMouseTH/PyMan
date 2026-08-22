#!/usr/bin/env python3
"""gRPC server สำหรับทดสอบ — เปิด Health service + Server Reflection ที่ 127.0.0.1:50999"""
from concurrent import futures

import grpc
from grpc_health.v1 import health, health_pb2, health_pb2_grpc
from grpc_reflection.v1alpha import reflection

server = grpc.server(futures.ThreadPoolExecutor(max_workers=4))
health_pb2_grpc.add_HealthServicer_to_server(health.HealthServicer(), server)
reflection.enable_server_reflection((
    health_pb2.DESCRIPTOR.services_by_name["Health"].full_name,
    reflection.SERVICE_NAME,
), server)
port = server.add_insecure_port("127.0.0.1:50999")
server.start()
print(f"READY {port}", flush=True)
server.wait_for_termination()
