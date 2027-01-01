from ultralytics import YOLO

class ObjectDetector:

    def __init__(self, model_path="yolov8n.pt"):

        print("Loading YOLO...")

        self.model = YOLO(str(model_path))

        print("YOLO Ready")

    def detect(self, frame):

        results = self.model(
            frame,
            verbose=False
        )

        return results[0]
