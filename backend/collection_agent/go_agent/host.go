package main

import (
	"fmt"
	"time"

	"github.com/shirou/gopsutil/v3/cpu"
	"github.com/shirou/gopsutil/v3/disk"
	"github.com/shirou/gopsutil/v3/load"
	"github.com/shirou/gopsutil/v3/mem"
	"github.com/shirou/gopsutil/v3/net"
)

// CollectHost 采集主机基础指标，额外返回网络 IO 累计计数器（用于调用方做速率计算）
func CollectHost() (metrics []Metric, netSent uint64, netRecv uint64, retErr error) {
	var errs []string

	// CPU 使用率：用 3s 采样间隔让内核做两次 /proc/stat 快照取平均
	// interval=0 依赖上次调用时刻，受其他采集任务影响导致偏低，不准确
	cpuPcts, err := cpu.Percent(3*time.Second, false)
	if err == nil && len(cpuPcts) > 0 {
		metrics = append(metrics, Metric{
			MetricType: "cpu_usage_percent",
			Value:      round2(cpuPcts[0]),
		})
	} else if err != nil {
		errs = append(errs, fmt.Sprintf("cpu: %v", err))
	}

	// 逻辑 CPU 核数
	cpuCount, err := cpu.Counts(true)
	if err == nil {
		metrics = append(metrics, Metric{
			MetricType: "cpu_count",
			Value:      cpuCount,
		})
	}

	// 内存
	vmStat, err := mem.VirtualMemory()
	if err == nil {
		metrics = append(metrics, Metric{
			MetricType: "memory_usage_percent",
			Value:      round2(vmStat.UsedPercent),
		})
		metrics = append(metrics, Metric{
			MetricType: "memory_total_mb",
			Value:      vmStat.Total / 1024 / 1024,
		})
		metrics = append(metrics, Metric{
			MetricType: "memory_available_mb",
			Value:      vmStat.Available / 1024 / 1024,
		})
	} else {
		errs = append(errs, fmt.Sprintf("mem: %v", err))
	}

	// Load Average
	avgStat, err := load.Avg()
	if err == nil {
		metrics = append(metrics, Metric{
			MetricType: "load_avg_1m",
			Value:      round2(avgStat.Load1),
		})
		metrics = append(metrics, Metric{
			MetricType: "load_avg_5m",
			Value:      round2(avgStat.Load5),
		})
	}

	// 磁盘（/）
	diskStat, err := disk.Usage("/")
	if err == nil {
		metrics = append(metrics, Metric{
			MetricType: "disk_usage_percent",
			Value:      round2(diskStat.UsedPercent),
			Extra:      map[string]any{"path": "/"},
		})
		metrics = append(metrics, Metric{
			MetricType: "disk_free_gb",
			Value:      round2(float64(diskStat.Free) / 1024 / 1024 / 1024),
			Extra:      map[string]any{"path": "/"},
		})
	}

	// 网络 IO（所有接口合计）—— 只返回累计计数器，速率由调用方计算
	ioCounters, err := net.IOCounters(false)
	if err == nil && len(ioCounters) > 0 {
		netSent = ioCounters[0].BytesSent
		netRecv = ioCounters[0].BytesRecv
	}

	if len(errs) > 0 && len(metrics) == 0 {
		retErr = fmt.Errorf("host metrics errors: %v", errs)
	}
	return
}

func round2(f float64) float64 {
	return float64(int(f*100+0.5)) / 100
}
