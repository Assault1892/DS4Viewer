import sys
from PySide6.QtWidgets import QApplication
from ds4_controller import DS4Controller
from gui import MainWindow

def main():
    # Initialize the Qt Application
    app = QApplication(sys.argv)
    app.setApplicationName("DS4Viewer")
    app.setApplicationDisplayName("DS4Viewer")
    
    # Enable anti-aliasing and nice styling properties
    app.setStyle("Fusion")
    
    # Create the controller model
    controller = DS4Controller()
    
    # Create and show the GUI main window
    window = MainWindow(controller)
    window.show()
    
    # Execute the application loop and ensure clean exit
    sys.exit(app.exec())

if __name__ == "__main__":
    main()
