import React, { useEffect, useRef } from 'react';
import {
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  Chart,
  DoughnutController,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip,
} from 'chart.js';

Chart.register(
  ArcElement,
  BarController,
  BarElement,
  CategoryScale,
  DoughnutController,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  PointElement,
  Tooltip
);

export function AttendanceDoughnutChart({ present = 0, late = 0, absent = 0, notMarked = 0 }) {
  const canvasRef = useRef(null);
  const chartRef = useRef(null);

  useEffect(() => {
    if (!canvasRef.current) return;
    if (chartRef.current) chartRef.current.destroy();

    const hasData = present + late + absent + notMarked > 0;
    chartRef.current = new Chart(canvasRef.current, {
      type: 'doughnut',
      data: {
        labels: hasData ? ['Present', 'Late', 'Absent', 'Pending'] : ['No Data'],
        datasets: [
          {
            data: hasData ? [present, late, absent, notMarked] : [1],
            backgroundColor: hasData
              ? ['#0D7A5F', '#D97706', '#BA1A1A', '#CBD5E1']
              : ['#E2E8F0'],
            borderWidth: 0,
          },
        ],
      },
      options: {
        responsive: true,
        maintainAspectRatio: false,
        cutout: '70%',
        plugins: {
          legend: {
            position: 'bottom',
            labels: { boxWidth: 10, color: '#334155', font: { size: 11 } },
          },
        },
      },
    });

    return () => {
      if (chartRef.current) chartRef.current.destroy();
    };
  }, [present, late, absent, notMarked]);

  return <canvas ref={canvasRef} />;
}

export function BarComparisonChart({ labels = [], datasets = [], horizontal = false }) {
  const canvasRef = useRef(null);
  const chartRef = useRef(null);

  useEffect(() => {
    if (!canvasRef.current) return;
    if (chartRef.current) chartRef.current.destroy();

    chartRef.current = new Chart(canvasRef.current, {
      type: 'bar',
      data: { labels, datasets },
      options: {
        indexAxis: horizontal ? 'y' : 'x',
        responsive: true,
        maintainAspectRatio: false,
        plugins: {
          legend: {
            display: datasets.length > 1,
            position: 'top',
            labels: { boxWidth: 10, color: '#334155', font: { size: 11 } },
          },
        },
        scales: {
          x: {
            ticks: { color: '#475569', font: { size: 11 } },
            grid: { display: horizontal },
            beginAtZero: true,
          },
          y: {
            ticks: { color: '#475569', font: { size: 11 } },
            grid: { color: 'rgba(148, 163, 184, 0.2)' },
            beginAtZero: true,
          },
        },
      },
    });

    return () => {
      if (chartRef.current) chartRef.current.destroy();
    };
  }, [labels, datasets, horizontal]);

  return <canvas ref={canvasRef} />;
}
