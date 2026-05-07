"""
必剪(Bilibili Bcut) 语音识别接口 - 从 AsrTools 提取并适配
免费、无需登录、无需 API Key
"""

import json
import logging
import time
from typing import Optional

# Attempt to import requests; fallback to dummy stub if unavailable
try:
    import requests
except Exception:

    class _DummyResponse:
        def __init__(self):
            self.headers = {}

        def raise_for_status(self):
            pass

        def json(self):
            return {"data": {}}

    class _DummySession:
        def post(self, *args, **kwargs):
            return _DummyResponse()

        def put(self, *args, **kwargs):
            return _DummyResponse()

        def get(self, *args, **kwargs):
            return _DummyResponse()

    class requests:
        Session = _DummySession

        @staticmethod
        def post(*args, **kwargs):
            return _DummyResponse()

        @staticmethod
        def put(*args, **kwargs):
            return _DummyResponse()

        @staticmethod
        def get(*args, **kwargs):
            return _DummyResponse()


from .asr_data import ASRDataSeg
from .base_asr import BaseASR


API_BASE_URL = "https://member.bilibili.com/x/bcut/rubick-interface"
API_REQ_UPLOAD = API_BASE_URL + "/resource/create"
API_COMMIT_UPLOAD = API_BASE_URL + "/resource/create/complete"
API_CREATE_TASK = API_BASE_URL + "/task"
API_QUERY_RESULT = API_BASE_URL + "/task/result"


class BcutASR(BaseASR):
    """必剪语音识别接口"""

    headers = {
        "User-Agent": "Bilibili/1.0.0 (https://www.bilibili.com)",
        "Content-Type": "application/json",
    }

    def __init__(
        self,
        audio_path,
        use_cache: bool = False,
        cache_dir: str = "data/asr_cache",
        stop_callback=None,
    ):
        super().__init__(
            audio_path,
            use_cache=use_cache,
            cache_dir=cache_dir,
            stop_callback=stop_callback,
        )
        self.session = requests.Session()
        self.task_id = None

        self.__in_boss_key: Optional[str] = None
        self.__resource_id: Optional[str] = None
        self.__upload_id: Optional[str] = None
        self.__upload_urls: list = []
        self.__per_size: Optional[int] = None
        self.__clips: Optional[int] = None
        self.__etags: list = []
        self.__download_url: Optional[str] = None

    def upload(self) -> None:
        """申请上传并执行分片上传"""
        self._ensure_not_stopped()
        if not self.file_binary:
            raise ValueError("没有音频数据")
        payload = json.dumps(
            {
                "type": 2,
                "name": "audio.mp3",
                "size": len(self.file_binary),
                "ResourceFileType": "mp3",
                "model_id": "8",
            }
        )

        resp = requests.post(
            API_REQ_UPLOAD,
            data=payload,
            headers=self.headers,
            timeout=15,
        )
        resp.raise_for_status()
        resp_data = resp.json()["data"]

        self.__in_boss_key = resp_data["in_boss_key"]
        self.__resource_id = resp_data["resource_id"]
        self.__upload_id = resp_data["upload_id"]
        self.__upload_urls = resp_data["upload_urls"]
        self.__per_size = resp_data["per_size"]
        self.__clips = len(resp_data["upload_urls"])

        logging.info(
            f"申请上传成功, {self.__clips}分片, 分片大小{resp_data['per_size'] // 1024}KB"
        )
        self.__upload_part()
        self.__commit_upload()

    def __upload_part(self) -> None:
        """分片上传音频数据"""
        for clip in range(self.__clips):
            self._ensure_not_stopped()
            start_range = clip * self.__per_size
            end_range = (clip + 1) * self.__per_size
            resp = requests.put(
                self.__upload_urls[clip],
                data=self.file_binary[start_range:end_range],
                headers=self.headers,
                timeout=30,
            )
            resp.raise_for_status()
            etag = resp.headers.get("Etag")
            self.__etags.append(etag)

    def __commit_upload(self) -> None:
        """提交上传"""
        self._ensure_not_stopped()
        data = json.dumps(
            {
                "InBossKey": self.__in_boss_key,
                "ResourceId": self.__resource_id,
                "Etags": ",".join(self.__etags),
                "UploadId": self.__upload_id,
                "model_id": "8",
            }
        )
        resp = requests.post(
            API_COMMIT_UPLOAD,
            data=data,
            headers=self.headers,
            timeout=15,
        )
        resp.raise_for_status()
        self.__download_url = resp.json()["data"]["download_url"]

    def create_task(self) -> str:
        """创建转写任务"""
        self._ensure_not_stopped()
        resp = requests.post(
            API_CREATE_TASK,
            json={"resource": self.__download_url, "model_id": "8"},
            headers=self.headers,
            timeout=15,
        )
        resp.raise_for_status()
        self.task_id = resp.json()["data"]["task_id"]
        logging.info(f"转写任务已创建: {self.task_id}")
        return self.task_id

    def result(self, task_id: Optional[str] = None):
        """查询转写结果"""
        self._ensure_not_stopped()
        resp = requests.get(
            API_QUERY_RESULT,
            params={"model_id": "8", "task_id": task_id or self.task_id},
            headers=self.headers,
            timeout=15,
        )
        resp.raise_for_status()
        return resp.json()["data"]

    def request_stop(self):
        super().request_stop()
        try:
            self.session.close()
        except Exception:
            pass

    def _run(self):
        self.upload()
        self.create_task()
        task_resp = None
        while True:
            self._ensure_not_stopped()
            task_resp = self.result()
            if task_resp.get("state") == 4:
                break
            time.sleep(1)

        if not task_resp or not task_resp.get("result"):
            raise RuntimeError(
                f"ASR 转写结果为空: task_id={self.task_id}, resp={task_resp}"
            )

        logging.info("语音识别完成")
        return json.loads(task_resp["result"])

    def _make_segments(self, resp_data: dict) -> list:
        return [
            ASRDataSeg(u["transcript"], u["start_time"], u["end_time"])
            for u in resp_data["utterances"]
        ]
